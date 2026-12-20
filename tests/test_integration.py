"""End-to-end tests inside Home Assistant against the fake inverter."""
from datetime import time, timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.fortress_modbus.const import DOMAIN

from .fake_inverter import FakeInverter


def make_entry(inv: FakeInverter, **options) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Fortress Inverter",
        unique_id=f"127.0.0.1:{inv.port}:1",
        data={"connection_type": "tcp", "host": "127.0.0.1", "port": inv.port, "slave": 1, "rtu_over_tcp": False},
        options=options,
    )


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def poll(hass: HomeAssistant) -> None:
    """Run one poll cycle now (real socket I/O, so don't rely on timers)."""
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


def enable(hass: HomeAssistant, *entity_ids: str) -> None:
    reg = er.async_get(hass)
    for eid in entity_ids:
        reg.async_update_entity(eid, disabled_by=None)


# ---------------------------------------------------------------- config flow
async def test_config_flow_tcp(hass: HomeAssistant, inverter) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "tcp"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"name": "Fortress", "host": "127.0.0.1", "port": inverter.port, "slave": 1, "rtu_over_tcp": False},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["connection_type"] == "tcp"
    await hass.async_block_till_done()


async def test_config_flow_cannot_connect(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "tcp"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"name": "x", "host": "127.0.0.1", "port": 1, "slave": 1, "rtu_over_tcp": False},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_config_flow_unsupported_device(hass: HomeAssistant, inverter) -> None:
    inverter.input.clear()  # device answers with illegal address for everything
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "tcp"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"name": "x", "host": "127.0.0.1", "port": inverter.port, "slave": 1, "rtu_over_tcp": False},
    )
    assert result["errors"] == {"base": "unsupported"}


async def test_duplicate_is_rejected(hass: HomeAssistant, inverter) -> None:
    make_entry(inverter).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "tcp"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"name": "x", "host": "127.0.0.1", "port": inverter.port, "slave": 1, "rtu_over_tcp": False},
    )
    assert result["type"] is FlowResultType.ABORT


# -------------------------------------------------------------------- sensors
async def test_inverter_and_battery_sensors(hass: HomeAssistant, inverter) -> None:
    entry = make_entry(inverter)
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.battery_count == 2

    g = lambda eid: hass.states.get(eid).state  # noqa: E731
    assert g("sensor.fortress_inverter_status") == "On-grid: PV + battery"
    assert g("sensor.fortress_inverter_battery_state_of_charge") == "85"
    assert g("sensor.fortress_inverter_solar_power") == "4300"
    assert g("sensor.fortress_inverter_battery_power") == "1300"
    assert g("sensor.fortress_inverter_grid_voltage") == "240.1"
    assert g("sensor.fortress_inverter_load_power") == "3050"
    assert g("sensor.fortress_inverter_warning") == "Battery communication failure"
    assert g("sensor.fortress_inverter_energy_cumulative_pv1") == "7019.6"
    assert g("sensor.fortress_inverter_energy_cumulative_pv2") == "300.0"
    assert g("sensor.fortress_inverter_energy_cumulative_pv3") == "0.0"
    assert g("sensor.fortress_inverter_solar_energy_total") == "7319.6"
    assert g("sensor.fortress_inverter_grid_voltage_l1_n") == "120.2"
    assert g("sensor.fortress_inverter_grid_voltage_l2_n") == "119.9"
    assert g("binary_sensor.fortress_inverter_grid_available") == "on"
    assert g("binary_sensor.fortress_inverter_fault_active") == "off"
    assert g("binary_sensor.fortress_inverter_warning_active") == "on"
    # the inverter reports 0xFFFF for an unused phase -> unavailable, not 6553.5 V
    assert g("sensor.fortress_inverter_battery_1_state_of_charge") == "80"
    assert g("sensor.fortress_inverter_battery_2_state_of_charge") == "81"
    assert g("sensor.fortress_inverter_battery_1_voltage") == "53.2"

    dev = hass.data["device_registry"].async_get_device(identifiers={(DOMAIN, f"{entry.entry_id}_battery_1")})
    assert dev.serial_number == "FP00ABC123"
    assert dev.via_device_id is not None


async def test_battery_count_override(hass: HomeAssistant, inverter) -> None:
    entry = make_entry(inverter, battery_count=1)
    await setup(hass, entry)
    assert hass.states.get("sensor.fortress_inverter_battery_1_state_of_charge")
    assert hass.states.get("sensor.fortress_inverter_battery_2_state_of_charge") is None


async def test_no_batteries(hass: HomeAssistant) -> None:
    inv = FakeInverter(batteries=0)
    await inv.start()
    try:
        entry = make_entry(inv)
        await setup(hass, entry)
        assert entry.state is ConfigEntryState.LOADED
        assert entry.runtime_data.battery_count == 0
        assert hass.states.get("sensor.fortress_inverter_battery_state_of_charge").state == "85"
    finally:
        await inv.stop()


async def test_unsupported_block_does_not_break_the_rest(hass: HomeAssistant) -> None:
    inv = FakeInverter(batteries=0, unsupported_input=(range(120, 160),))
    await inv.start()
    try:
        entry = make_entry(inv)
        await setup(hass, entry)
        assert entry.state is ConfigEntryState.LOADED
        assert hass.states.get("sensor.fortress_inverter_solar_power").state == "4300"
        assert hass.states.get("sensor.fortress_inverter_load_power").state == "3050"
        # block is skipped after repeated rejections, not hammered every poll
        for _ in range(5):
            await poll(hass)
        reads_of_bad_block = [r for r in inv.requests if r[:2] == (4, 120)]
        assert len(reads_of_bad_block) == 3  # 3 strikes, then backed off
    finally:
        await inv.stop()


async def test_cumulative_counter_ignores_one_off_glitch(hass: HomeAssistant, inverter) -> None:
    await setup(hass, make_entry(inverter))
    eid = "sensor.fortress_inverter_grid_import_energy_total"
    assert hass.states.get(eid).state == "25.0"
    inverter.set_input(58, 0)  # corrupted read: counter "reset"
    await poll(hass)
    assert hass.states.get(eid).state == "25.0"
    inverter.set_input(58, 300)  # real value moves on
    await poll(hass)
    assert hass.states.get(eid).state == "30.0"


async def test_short_outage_keeps_values_long_outage_goes_unavailable(hass: HomeAssistant, inverter) -> None:
    await setup(hass, make_entry(inverter))
    eid = "sensor.fortress_inverter_solar_power"
    inverter.silent = True
    await poll(hass)
    await poll(hass)
    assert hass.states.get(eid).state == "4300"  # tolerated
    await poll(hass)
    assert hass.states.get(eid).state == STATE_UNAVAILABLE
    inverter.silent = False
    await poll(hass)
    assert hass.states.get(eid).state == "4300"


async def test_setup_retries_when_inverter_is_offline(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, title="x", unique_id="a",
        data={"connection_type": "tcp", "host": "127.0.0.1", "port": 1, "slave": 1},
    )
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


# --------------------------------------------------------------------- writes
async def test_writes_blocked_by_default(hass: HomeAssistant, inverter) -> None:
    await setup(hass, make_entry(inverter))
    with pytest.raises(HomeAssistantError, match="disabled"):
        await hass.services.async_call(
            "number", "set_value",
            {"entity_id": "number.fortress_inverter_ac_charge_soc_limit", "value": 90}, blocking=True,
        )
    assert inverter.writes == []


async def test_number_switch_time_writes(hass: HomeAssistant, inverter) -> None:
    await setup(hass, make_entry(inverter, enable_writes=True))
    enable(hass, "time.fortress_inverter_ac_charge_start_time_1")  # already enabled by default; no-op

    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.fortress_inverter_ac_charge_soc_limit", "value": 90}, blocking=True,
    )
    assert inverter.writes[-1] == (67, 90)
    assert hass.states.get("number.fortress_inverter_ac_charge_soc_limit").state == "90"

    # Switch: turning forced discharge on must keep AC charge (bit 7) and feed-in (bit 15).
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.fortress_inverter_forced_discharge"}, blocking=True
    )
    assert inverter.writes[-1] == (21, (1 << 7) | (1 << 10) | (1 << 15))
    assert hass.states.get("switch.fortress_inverter_forced_discharge").state == "on"
    assert hass.states.get("switch.fortress_inverter_ac_charge").state == "on"

    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.fortress_inverter_ac_charge"}, blocking=True
    )
    assert inverter.writes[-1] == (21, (1 << 10) | (1 << 15))

    # Turning something already off off again writes nothing.
    count = len(inverter.writes)
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.fortress_inverter_ac_charge"}, blocking=True
    )
    assert len(inverter.writes) == count

    assert hass.states.get("time.fortress_inverter_ac_charge_start_time_1").state == "22:30:00"
    assert hass.states.get("time.fortress_inverter_ac_charge_end_time_1").state == "06:00:00"
    await hass.services.async_call(
        "time", "set_value",
        {"entity_id": "time.fortress_inverter_ac_charge_start_time_1", "time": time(23, 15)}, blocking=True,
    )
    assert inverter.writes[-1] == (68, (15 << 8) | 23)
    assert hass.states.get("time.fortress_inverter_ac_charge_start_time_1").state == "23:15:00"


async def test_rejected_write_raises_clear_error(hass: HomeAssistant, inverter) -> None:
    await setup(hass, make_entry(inverter, enable_writes=True))
    inverter.reject_writes = True
    with pytest.raises(HomeAssistantError, match="rejected"):
        await hass.services.async_call(
            "number", "set_value",
            {"entity_id": "number.fortress_inverter_ac_charge_soc_limit", "value": 80}, blocking=True,
        )


# ------------------------------------------------------------------- services
async def test_read_registers_service(hass: HomeAssistant, inverter) -> None:
    await setup(hass, make_entry(inverter))
    resp = await hass.services.async_call(
        DOMAIN, "read_registers",
        {"register_type": "holding", "address": 64, "count": 3}, blocking=True, return_response=True,
    )
    assert resp["registers"] == {"64": 100, "65": 100, "66": 50}
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN, "read_registers",
            {"register_type": "input", "address": 9000, "count": 1}, blocking=True, return_response=True,
        )


async def test_options_reload_and_unload(hass: HomeAssistant, inverter) -> None:
    entry = make_entry(inverter)
    await setup(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 30, "battery_count": 0, "enable_writes": True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.writes_enabled
    assert entry.runtime_data.update_interval == timedelta(seconds=30)
    await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_diagnostics(hass: HomeAssistant, inverter) -> None:
    from custom_components.fortress_modbus.diagnostics import async_get_config_entry_diagnostics

    entry = make_entry(inverter)
    await setup(hass, entry)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["entry"]["host"] == "**REDACTED**"
    assert diag["polling"]["battery_count"] == 2
    assert "battery1_serial" not in diag["data"]
