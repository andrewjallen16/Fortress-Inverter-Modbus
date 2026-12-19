import pytest

from custom_components.fortress_modbus import client as client_mod

from .fake_inverter import FakeInverter


@pytest.fixture(autouse=True)
def _allow_local_sockets(socket_enabled):
    """The fake inverter is a real TCP server on localhost."""
    yield


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def fast_modbus(monkeypatch):
    monkeypatch.setattr(client_mod, "REQUEST_DELAY", 0)
    monkeypatch.setattr(client_mod, "REQUEST_TIMEOUT", 0.5)
    monkeypatch.setattr(client_mod, "REQUEST_RETRIES", 0)


@pytest.fixture
async def inverter():
    inv = FakeInverter(batteries=2)
    await inv.start()
    yield inv
    await inv.stop()
