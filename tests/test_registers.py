"""Pure-Python tests for register decoding."""
import pytest

from custom_components.fortress_modbus import registers as r
from custom_components.fortress_modbus.const import BATTERY_MARKER

from .fake_inverter import INPUT_SNAPSHOT, _battery_block


def _regs(block: r.Block, table: dict[int, int]) -> list[int]:
    return [table.get(block.start + i, 0) for i in range(block.count)]


@pytest.fixture
def raw() -> dict:
    out: dict = {}
    for block in r.INPUT_BLOCKS:
        out.update(r.decode_block(block, _regs(block, INPUT_SNAPSHOT)))
    return out


def test_snapshot_values_are_real_16bit_registers():
    assert all(0 <= v <= 0xFFFF for v in INPUT_SNAPSHOT.values())


def test_every_field_is_covered_by_a_block():
    for fields, blocks in ((r.INPUT_FIELDS, r.INPUT_BLOCKS), (r.HOLDING_FIELDS, r.HOLDING_BLOCKS)):
        for f in fields:
            assert any(b.contains(f) for b in blocks), f"{f.key} not inside any read block"


def test_keys_are_unique_across_both_maps():
    keys = [f.key for f in (*r.INPUT_FIELDS, *r.HOLDING_FIELDS)]
    assert len(keys) == len(set(keys))


def test_blocks_stay_within_40_registers():
    assert all(b.count <= 40 for b in (*r.INPUT_BLOCKS, *r.HOLDING_BLOCKS))


def test_scalar_scaling(raw):
    assert raw["pv1_voltage"] == 360.1
    assert raw["battery_voltage"] == 53.2
    assert raw["grid_voltage_r"] == 240.1
    assert raw["grid_frequency"] == 59.99
    assert raw["battery_discharge_power"] == 1300
    assert raw["inverter_current"] == 12.9
    assert raw["power_factor"] == 0.998


def test_split_byte_register(raw):
    assert raw["battery_soc"] == 85
    assert raw["battery_soh"] == 97


def test_signed_values(raw):
    assert raw["bms_current"] == -13.0
    assert raw["bms_max_cell_temperature"] == 26.5


def test_u32_is_low_word_first(raw):
    assert raw["pv1_energy_total"] == 0x0001_1234 / 10
    assert raw["runtime_seconds"] == 86400 * 3 + 120
    assert raw["load_energy_total"] == 9000.0


def test_out_of_range_voltage_becomes_none(raw):
    assert raw["grid_voltage_s"] is None


def test_bit_fields():
    regs = [0] * 40
    regs[21] = (1 << 7) | (1 << 15)
    out = r.decode_block(r.HOLDING_BLOCKS[0], regs)
    assert out["func_ac_charge"] == 1
    assert out["func_feed_in_grid"] == 1
    assert out["func_forced_discharge"] == 0
    assert out["func_eps"] == 0


def test_time_roundtrip():
    assert r.decode_time(r.encode_time(22, 30)) == (22, 30)
    assert r.encode_time(6, 0) == 6
    assert r.decode_time(0xFFFF) is None
    assert r.decode_time(None) is None


def test_battery_decode():
    bat = r.decode_battery(_battery_block("FP00ABC123", 80))
    assert bat is not None
    assert bat["soc"] == 80 and bat["soh"] == 99
    assert bat["voltage"] == 53.2
    assert bat["current"] == 13.0
    assert bat["power"] == pytest.approx(691.6)
    assert bat["capacity"] == 105
    assert bat["remaining_capacity"] == 84.0
    assert bat["cell_voltage_delta"] == pytest.approx(0.02)
    assert bat["cell_temperature_delta"] == pytest.approx(2.4)
    assert bat["firmware"] == "1.7"
    assert bat["serial"] == "FP00ABC123"


def test_empty_battery_slot_is_ignored():
    assert r.decode_battery([0] * 30) is None
    assert r.decode_battery([0] * 10) is None
    regs = [0] * 30
    regs[2] = BATTERY_MARKER
    assert r.decode_battery(regs) is not None


def test_derived_values(raw):
    data = dict(raw)
    r.derive(data)
    assert data["status"] == "On-grid: PV + battery"
    assert data["pv_power"] == 4300
    assert data["battery_power"] == 1300
    assert data["grid_power"] == 0
    assert data["fault"] == "None"
    assert data["warning"] == "Battery communication failure"
    assert data["ac_input"] == "Grid"
    assert data["runtime_days"] == pytest.approx(3.0, abs=0.01)
    assert "load_power_estimated" not in data


def test_load_is_estimated_when_firmware_lacks_the_register(raw):
    data = {k: v for k, v in raw.items() if not k.startswith("load_")}
    r.derive(data)
    assert data["load_power"] == 5600
    assert data["load_power_estimated"] is True


def test_derive_is_safe_on_empty_data():
    data: dict = {}
    r.derive(data)
    assert "pv_power" not in data and "battery_power" not in data
