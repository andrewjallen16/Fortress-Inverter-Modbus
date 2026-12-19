"""Client tests against a real (fake-inverter) Modbus TCP server."""
import pytest

from custom_components.fortress_modbus import client as c
from custom_components.fortress_modbus import registers as r
from custom_components.fortress_modbus.const import CONF_CONNECTION_TYPE, CONNECTION_TCP

from .fake_inverter import FakeInverter


def make_client(inv: FakeInverter, **extra) -> c.FortressClient:
    return c.FortressClient(
        {CONF_CONNECTION_TYPE: CONNECTION_TCP, "host": "127.0.0.1", "port": inv.port, "slave": 1, **extra}
    )


async def test_read_input_and_holding(inverter):
    client = make_client(inverter)
    regs = await client.read(r.INPUT, 0, 40)
    assert regs[0] == 0x14 and len(regs) == 40
    hold = await client.read(r.HOLDING, 64, 4)
    assert hold == [100, 100, 50, 100]
    await client.close()


async def test_illegal_address_is_a_rejection_not_a_disconnect(inverter):
    client = make_client(inverter)
    with pytest.raises(c.FortressRejectedError) as err:
        await client.read(r.INPUT, 5000 + 30 * 5, 30)  # no 6th battery
    assert err.value.permanent
    # ...and the connection is still usable afterwards.
    assert (await client.read(r.INPUT, 0, 1))[0] == 0x14
    await client.close()


async def test_write_register(inverter):
    client = make_client(inverter)
    await client.write_register(66, 77)
    assert inverter.writes == [(66, 77)]
    assert (await client.read(r.HOLDING, 66, 1)) == [77]
    await client.close()


async def test_rejected_write(inverter):
    inverter.reject_writes = True
    client = make_client(inverter)
    with pytest.raises(c.FortressRejectedError):
        await client.write_register(66, 10)
    await client.close()


async def test_connection_refused():
    client = c.FortressClient({CONF_CONNECTION_TYPE: CONNECTION_TCP, "host": "127.0.0.1", "port": 1, "slave": 1})
    with pytest.raises(c.FortressConnectionError):
        await client.read(r.INPUT, 0, 1)


async def test_reconnects_after_the_inverter_drops_the_socket(inverter, monkeypatch):
    monkeypatch.setattr(c, "REQUEST_TIMEOUT", 0.3)
    monkeypatch.setattr(c, "REQUEST_RETRIES", 1)
    client = make_client(inverter)
    await client.read(r.INPUT, 0, 1)
    inverter.drop_next = 10  # kills the retries too
    with pytest.raises(c.FortressConnectionError):
        await client.read(r.INPUT, 0, 1)
    inverter.drop_next = 0
    assert (await client.read(r.INPUT, 0, 1))[0] == 0x14  # transparently reconnected
    await client.close()


async def test_timeout_surfaces_as_connection_error(inverter, monkeypatch):
    monkeypatch.setattr(c, "REQUEST_TIMEOUT", 0.2)
    monkeypatch.setattr(c, "REQUEST_RETRIES", 0)
    inverter.silent = True
    client = make_client(inverter)
    with pytest.raises(c.FortressConnectionError):
        await client.read(r.INPUT, 0, 1)
    await client.close()


async def test_wrong_unit_id_times_out(inverter, monkeypatch):
    monkeypatch.setattr(c, "REQUEST_TIMEOUT", 0.2)
    monkeypatch.setattr(c, "REQUEST_RETRIES", 0)
    client = make_client(inverter, slave=7)
    with pytest.raises(c.FortressConnectionError):
        await client.read(r.INPUT, 0, 1)
    await client.close()


def test_unit_keyword_matches_installed_pymodbus():
    assert c.UNIT_KWARG in {"device_id", "slave", "unit"}


async def test_serial_port_that_does_not_exist_is_a_clean_connection_error():
    client = c.FortressClient(
        {CONF_CONNECTION_TYPE: "serial", "serial_port": "/dev/does-not-exist", "baudrate": 19200, "slave": 1}
    )
    with pytest.raises(c.FortressConnectionError):
        await client.read(r.INPUT, 0, 1)
    await client.close()


@pytest.mark.parametrize(("rtu", "expected"), [(True, "rtu"), (False, "socket")])
def test_framer_selection(monkeypatch, rtu, expected):
    seen = {}

    class Recorder:
        def __init__(self, host, **kwargs):
            seen.update(kwargs)

    monkeypatch.setattr(c, "AsyncModbusTcpClient", Recorder)
    c.FortressClient(
        {CONF_CONNECTION_TYPE: CONNECTION_TCP, "host": "h", "port": 1, "slave": 1, "rtu_over_tcp": rtu}
    )._build()
    assert seen["framer"].value == expected
