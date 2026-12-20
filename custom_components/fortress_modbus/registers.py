"""Register map and decoding for Fortress / LuxPower / EG4 family inverters.

This module has no Home Assistant dependency so it can be unit tested on its
own. Everything is declarative: a :class:`Field` says where a value lives and
how to turn raw 16-bit words into a number, and the coordinator simply reads
the blocks and runs the fields over them.

Register layout (input registers = function 0x04, holding = 0x03) follows the
LuxPower protocol that EG4 and Fortress Power hybrid inverters share.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Iterable

from .const import (
    AC_INPUT_TYPES,
    BATTERY_BASE_ADDRESS,
    BATTERY_BLOCK_SIZE,
    BATTERY_MARKER,
    FAULT_CODES,
    INVERTER_STATUS_CODES,
    WARNING_CODES,
    decode_bitmask,
)

INPUT: Final = "input"
HOLDING: Final = "holding"

# Field kinds
U16: Final = "u16"
S16: Final = "s16"
U32: Final = "u32"  # two registers, LOW word first
LOW_BYTE: Final = "lo"
HIGH_BYTE: Final = "hi"
BITS: Final = "bits"
POWER_FACTOR: Final = "pf"  # 1..1000 = +x/1000, 1001..1999 = -(x-1000)/1000


@dataclass(frozen=True, slots=True)
class Field:
    """One value inside a register block."""

    key: str
    address: int
    kind: str = U16
    scale: float = 1.0
    shift: int = 0  # BITS only
    mask: int = 1  # BITS only
    valid_max: float | None = None  # decoded values above this become None
    monotonic: bool = False  # cumulative counter: ignore one-off decreases

    @property
    def width(self) -> int:
        return 2 if self.kind == U32 else 1

    def decode(self, regs: list[int], start: int) -> float | int | None:
        """Decode this field from a register block that begins at ``start``."""
        offset = self.address - start
        if offset < 0 or offset + self.width > len(regs):
            return None
        raw = regs[offset]
        if self.kind == U16:
            value: float | int = raw
        elif self.kind == S16:
            value = raw - 0x10000 if raw & 0x8000 else raw
        elif self.kind == U32:
            value = (regs[offset + 1] << 16) | raw
        elif self.kind == LOW_BYTE:
            value = raw & 0xFF
        elif self.kind == HIGH_BYTE:
            value = raw >> 8
        elif self.kind == BITS:
            value = (raw >> self.shift) & self.mask
        elif self.kind == POWER_FACTOR:
            if raw <= 1000:
                value = raw / 1000
            elif raw < 2000:
                value = (1000 - raw) / 1000
            else:
                return None
        else:  # pragma: no cover - guarded by tests
            raise ValueError(f"Unknown field kind {self.kind}")
        if self.scale != 1.0:
            value = round(value * self.scale, 4)
        if self.valid_max is not None and value > self.valid_max:
            return None
        return value


@dataclass(frozen=True, slots=True)
class Block:
    """A contiguous register read."""

    function: str
    start: int
    count: int

    @property
    def name(self) -> str:
        return f"{self.function}_{self.start}_{self.count}"

    def contains(self, field: Field) -> bool:
        return self.start <= field.address and field.address + field.width <= self.start + self.count


def _f(key: str, address: int, kind: str = U16, scale: float = 1.0, **kw) -> Field:
    return Field(key, address, kind, scale, **kw)


def _bit(key: str, address: int, bit: int, width: int = 1) -> Field:
    return Field(key, address, BITS, shift=bit, mask=(1 << width) - 1)


def _energy_total(key: str, address: int) -> Field:
    return Field(key, address, U32, 0.1, monotonic=True)


# ---------------------------------------------------------------------------
# Input registers (live data)
# ---------------------------------------------------------------------------
INPUT_FIELDS: Final[tuple[Field, ...]] = (
    # --- 0..39 : real-time ---------------------------------------------------
    _f("status_code", 0),
    _f("pv1_voltage", 1, scale=0.1),
    _f("pv2_voltage", 2, scale=0.1),
    _f("pv3_voltage", 3, scale=0.1),
    _f("battery_voltage", 4, scale=0.1),
    _f("battery_soc", 5, LOW_BYTE),
    _f("battery_soh", 5, HIGH_BYTE),
    _f("pv1_power", 7),
    _f("pv2_power", 8),
    _f("pv3_power", 9),
    _f("battery_charge_power", 10),
    _f("battery_discharge_power", 11),
    _f("grid_voltage_r", 12, scale=0.1, valid_max=400),
    _f("grid_voltage_s", 13, scale=0.1, valid_max=400),
    _f("grid_voltage_t", 14, scale=0.1, valid_max=400),
    _f("grid_frequency", 15, scale=0.01),
    _f("inverter_power", 16),
    _f("ac_charge_power", 17),
    _f("inverter_current", 18, scale=0.01),
    _f("power_factor", 19, POWER_FACTOR),
    _f("eps_voltage_r", 20, scale=0.1, valid_max=400),
    _f("eps_voltage_s", 21, scale=0.1, valid_max=400),
    _f("eps_voltage_t", 22, scale=0.1, valid_max=400),
    _f("eps_frequency", 23, scale=0.01),
    _f("eps_power", 24),
    _f("eps_apparent_power", 25),
    _f("grid_export_power", 26),
    _f("grid_import_power", 27),
    _f("pv1_energy_today", 28, scale=0.1),
    _f("pv2_energy_today", 29, scale=0.1),
    _f("pv3_energy_today", 30, scale=0.1),
    _f("inverter_energy_today", 31, scale=0.1),
    _f("ac_charge_energy_today", 32, scale=0.1),
    _f("battery_charge_energy_today", 33, scale=0.1),
    _f("battery_discharge_energy_today", 34, scale=0.1),
    _f("eps_energy_today", 35, scale=0.1),
    _f("grid_export_energy_today", 36, scale=0.1),
    _f("grid_import_energy_today", 37, scale=0.1),
    _f("bus1_voltage", 38, scale=0.1),
    _f("bus2_voltage", 39, scale=0.1),
    # --- 40..79 : lifetime totals, faults, temperatures ----------------------
    _energy_total("pv1_energy_total", 40),
    _energy_total("pv2_energy_total", 42),
    _energy_total("pv3_energy_total", 44),
    _energy_total("inverter_energy_total", 46),
    _energy_total("ac_charge_energy_total", 48),
    _energy_total("battery_charge_energy_total", 50),
    _energy_total("battery_discharge_energy_total", 52),
    _energy_total("eps_energy_total", 54),
    _energy_total("grid_export_energy_total", 56),
    _energy_total("grid_import_energy_total", 58),
    _f("fault_code", 60, U32),
    _f("warning_code", 62, U32),
    _f("temperature_inner", 64, S16),
    _f("temperature_radiator_1", 65, S16),
    _f("temperature_radiator_2", 66, S16),
    _f("temperature_battery", 67, S16),
    _f("runtime_seconds", 69, U32),
    _bit("ac_input_type", 77, 0),
    # --- 80..119 : BMS data as seen by the inverter --------------------------
    _f("bms_max_charge_current", 81, scale=0.01),
    _f("bms_max_discharge_current", 82, scale=0.01),
    _f("bms_charge_voltage_ref", 83, scale=0.1),
    _f("bms_discharge_cutoff_voltage", 84, scale=0.1),
    _f("battery_parallel_count", 96),
    _f("battery_capacity_ah", 97),
    _f("bms_current", 98, S16, 0.01),  # 0.01 A per Lux protocol V20
    _f("bms_fault_code", 99),
    _f("bms_warning_code", 100),
    _f("bms_max_cell_voltage", 101, scale=0.001),
    _f("bms_min_cell_voltage", 102, scale=0.001),
    _f("bms_max_cell_temperature", 103, S16, 0.1),
    _f("bms_min_cell_temperature", 104, S16, 0.1),
    _f("bms_cycle_count", 106),
    # --- 120..159 : generator / split-phase / AC-coupled ---------------------
    _f("bus_p_voltage", 120, scale=0.1),
    _f("generator_voltage", 121, scale=0.1),
    _f("generator_frequency", 122, scale=0.01),
    _f("generator_power", 123),
    _f("generator_energy_today", 124, scale=0.1),
    _energy_total("generator_energy_total", 125),
    _f("eps_l1n_voltage", 127, scale=0.1, valid_max=400),
    _f("eps_l2n_voltage", 128, scale=0.1, valid_max=400),
    _f("eps_l1n_power", 129),
    _f("eps_l2n_power", 130),
    _f("ac_coupled_power", 153),
    # --- 193..204 : per-leg values on split-phase (US) models ----------------
    _f("grid_voltage_l1n", 193, scale=0.1, valid_max=400),
    _f("grid_voltage_l2n", 194, scale=0.1, valid_max=400),
    _f("generator_voltage_l1n", 195, scale=0.1, valid_max=400),
    _f("generator_voltage_l2n", 196, scale=0.1, valid_max=400),
    _f("inverter_power_l1n", 197),
    _f("inverter_power_l2n", 198),
    _f("ac_charge_power_l1n", 199),
    _f("ac_charge_power_l2n", 200),
    _f("grid_export_power_l1n", 201),
    _f("grid_export_power_l2n", 202),
    _f("grid_import_power_l1n", 203),
    _f("grid_import_power_l2n", 204),
    # --- 170.. : load --------------------------------------------------------
    _f("load_power", 170),
    _f("load_energy_today", 171, scale=0.1),
    _energy_total("load_energy_total", 172),
)

# 40-register aligned reads are what the LuxPower tooling itself uses and are
# accepted by every firmware seen so far. The load block is tiny on purpose.
INPUT_BLOCKS: Final[tuple[Block, ...]] = (
    Block(INPUT, 0, 40),
    Block(INPUT, 40, 40),
    Block(INPUT, 80, 40),
    Block(INPUT, 120, 40),
    Block(INPUT, 170, 4),
    # Each read must stay inside one 40-register group (160-199, 200-239).
    Block(INPUT, 193, 7),
    Block(INPUT, 200, 5),
)
# The first block is what tells us the inverter is alive.
CORE_BLOCK: Final = INPUT_BLOCKS[0]


# ---------------------------------------------------------------------------
# Holding registers (settings)
# ---------------------------------------------------------------------------
FUNCTION_REGISTER: Final = 21  # bit-field of function enables


def _slot_fields(prefix: str, first_address: int) -> list[Field]:
    names = ("1_start", "1_end", "2_start", "2_end", "3_start", "3_end")
    return [_f(f"{prefix}_{n}", first_address + i) for i, n in enumerate(names)]


HOLDING_FIELDS: Final[tuple[Field, ...]] = (
    # Function-enable bit-field (register 21)
    _bit("func_eps", 21, 0),
    _bit("func_ac_charge", 21, 7),
    _bit("func_seamless_switch", 21, 8),
    _bit("func_standby", 21, 9),
    _bit("func_forced_discharge", 21, 10),
    _bit("func_forced_charge", 21, 11),
    _bit("func_feed_in_grid", 21, 15),
    # Charge / discharge limits
    _f("charge_power_percent", 64),
    _f("discharge_power_percent", 65),
    _f("ac_charge_power_percent", 66),
    _f("ac_charge_soc_limit", 67),
    *_slot_fields("ac_charge_slot", 68),
    _f("forced_discharge_power_percent", 82),
    _f("forced_discharge_stop_soc", 83),
    *_slot_fields("forced_discharge_slot", 84),
    _f("charge_voltage_ref", 99, scale=0.1),
    _f("discharge_cutoff_voltage", 100, scale=0.1),
    _f("charge_current_limit", 101),
    _f("discharge_current_limit", 102),
    _f("ongrid_discharge_cutoff_soc", 105),
    _f("system_type", 112),
    _f("offgrid_discharge_cutoff_soc", 125),
    _f("float_charge_voltage", 144, scale=0.1),
    _f("output_priority", 145),
    _f("battery_capacity_setting", 147),
    _f("battery_nominal_voltage", 148, scale=0.1),
    _f("equalization_voltage", 149, scale=0.1),
    _f("ac_charge_start_voltage", 158, scale=0.1),
    _f("ac_charge_end_voltage", 159, scale=0.1),
    _f("ac_charge_start_soc", 160),
    _f("ac_charge_end_soc", 161),
    _f("battery_low_voltage", 162, scale=0.1),
    _f("battery_low_back_voltage", 163, scale=0.1),
    _f("battery_low_soc", 164),
    _f("battery_low_back_soc", 165),
    _f("battery_low_to_utility_voltage", 166, scale=0.1),
    _f("battery_low_to_utility_soc", 167),
    _f("ac_charge_battery_current", 168, scale=0.1),
    _f("ongrid_discharge_cutoff_voltage", 169, scale=0.1),
    _f("max_grid_input_power", 176),
)

HOLDING_BLOCKS: Final[tuple[Block, ...]] = (
    Block(HOLDING, 0, 40),
    Block(HOLDING, 40, 40),
    Block(HOLDING, 80, 40),
    Block(HOLDING, 120, 40),
    Block(HOLDING, 160, 40),
)

HOLDING_BY_ADDRESS: Final[dict[int, tuple[Field, ...]]] = {}
for _field in HOLDING_FIELDS:
    HOLDING_BY_ADDRESS.setdefault(_field.address, ())
    HOLDING_BY_ADDRESS[_field.address] += (_field,)


def fields_for_block(block: Block) -> tuple[Field, ...]:
    fields = INPUT_FIELDS if block.function == INPUT else HOLDING_FIELDS
    return tuple(f for f in fields if block.contains(f))


# ---------------------------------------------------------------------------
# Decoding helpers
# ---------------------------------------------------------------------------
def decode_fields(fields: Iterable[Field], start: int, regs: list[int]) -> dict[str, float | int | None]:
    return {f.key: f.decode(regs, start) for f in fields}


def decode_block(block: Block, regs: list[int]) -> dict[str, float | int | None]:
    """Decode every known field in a freshly read block."""
    return decode_fields(fields_for_block(block), block.start, regs)


def decode_time(raw: int | None) -> tuple[int, int] | None:
    """Schedule registers hold the hour in the low byte, minute in the high."""
    if raw is None:
        return None
    hour, minute = raw & 0xFF, raw >> 8
    if hour > 23 or minute > 59:
        return None
    return hour, minute


def encode_time(hour: int, minute: int) -> int:
    return (minute << 8) | hour


# ---------------------------------------------------------------------------
# Battery blocks (input registers 5000 + 30 * n)
# ---------------------------------------------------------------------------
def battery_block(index: int) -> Block:
    """Block for the n-th battery (0-based)."""
    return Block(INPUT, BATTERY_BASE_ADDRESS + BATTERY_BLOCK_SIZE * index, BATTERY_BLOCK_SIZE)


def battery_looks_valid(regs: list[int]) -> bool:
    """True when a 30-register battery block holds a real, communicating pack."""
    if len(regs) < BATTERY_BLOCK_SIZE:
        return False
    if regs[2] == BATTERY_MARKER:
        return True
    return 0 < regs[3] < 2000 and regs[8] > 0


def decode_battery(regs: list[int]) -> dict[str, float | int | str] | None:
    """Decode one battery block. Returns None if the slot is empty."""
    if not battery_looks_valid(regs):
        return None

    def s16(v: int) -> int:
        return v - 0x10000 if v & 0x8000 else v

    capacity = regs[3]
    voltage = regs[8] / 100
    current = s16(regs[9]) / 10
    soc = regs[10] & 0xFF
    max_cell_v = regs[14] / 1000
    min_cell_v = regs[15] / 1000
    max_cell_t = s16(regs[12]) / 10
    min_cell_t = s16(regs[13]) / 10

    serial = "".join(
        chr(c) for word in regs[19:26] for c in (word & 0xFF, word >> 8) if 32 < c < 127
    )
    fw = regs[18]

    return {
        "capacity": capacity,
        "system_capacity": regs[4],
        "max_charge_current": regs[5] / 10,
        "max_discharge_current": regs[6] / 10,
        "voltage": voltage,
        "current": current,
        "power": round(voltage * current, 1),
        "soc": soc,
        "soh": regs[10] >> 8,
        "remaining_capacity": round(capacity * soc / 100, 1),
        "cycle_count": regs[11],
        "max_cell_temperature": max_cell_t,
        "min_cell_temperature": min_cell_t,
        "cell_temperature_delta": round(max_cell_t - min_cell_t, 1),
        "max_cell_voltage": max_cell_v,
        "min_cell_voltage": min_cell_v,
        "cell_voltage_delta": round(max_cell_v - min_cell_v, 3),
        "firmware": f"{fw >> 8}.{fw & 0xFF}",
        "serial": serial,
    }


# ---------------------------------------------------------------------------
# Derived / calculated values
# ---------------------------------------------------------------------------
def _num(data: dict, key: str) -> float | None:
    value = data.get(key)
    return value if isinstance(value, (int, float)) else None


def derive(data: dict) -> None:
    """Add calculated values to ``data`` in place.

    Call this on a fresh copy of the raw decoded values every poll so derived
    values never get stuck on a stale result.
    """
    status = _num(data, "status_code")
    if status is not None:
        data["status"] = INVERTER_STATUS_CODES.get(int(status), f"Unknown (0x{int(status):02X})")

    ac_type = _num(data, "ac_input_type")
    if ac_type is not None:
        data["ac_input"] = AC_INPUT_TYPES.get(int(ac_type), "Unknown")

    fault = _num(data, "fault_code")
    if fault is not None:
        data["fault"] = decode_bitmask(int(fault), FAULT_CODES)
    warning = _num(data, "warning_code")
    if warning is not None:
        data["warning"] = decode_bitmask(int(warning), WARNING_CODES)

    pv = [_num(data, f"pv{i}_power") for i in (1, 2, 3)]
    if any(v is not None for v in pv):
        data["pv_power"] = sum(v or 0 for v in pv)
    for suffix in ("energy_today", "energy_total"):
        parts = [_num(data, f"pv{i}_{suffix}") for i in (1, 2, 3)]
        if any(v is not None for v in parts):
            data[f"pv_{suffix}"] = round(sum(v or 0 for v in parts), 1)

    charge = _num(data, "battery_charge_power")
    discharge = _num(data, "battery_discharge_power")
    if charge is not None and discharge is not None:
        # Positive = discharging, matching Home Assistant's energy dashboard.
        data["battery_power"] = discharge - charge

    imp, exp = _num(data, "grid_import_power"), _num(data, "grid_export_power")
    if imp is not None and exp is not None:
        # Positive = importing from the grid.
        data["grid_power"] = imp - exp

    # Older firmware has no load register: estimate it from the energy balance.
    if _num(data, "load_power") is None and None not in (imp, exp, charge, discharge):
        data["load_power"] = max(
            0.0, (data.get("pv_power") or 0) + discharge - charge + imp - exp  # type: ignore[operator]
        )
        data["load_power_estimated"] = True

    runtime = _num(data, "runtime_seconds")
    if runtime is not None:
        data["runtime_days"] = round(runtime / 86400, 2)


FIELD_BY_KEY: Final[dict[str, Field]] = {f.key: f for f in (*INPUT_FIELDS, *HOLDING_FIELDS)}
