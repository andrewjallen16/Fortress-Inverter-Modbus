"""Constants for the Fortress Power Modbus integration."""
from __future__ import annotations

DOMAIN = "fortress_modbus"
MANUFACTURER = "Fortress Power"

# --- Config entry data -------------------------------------------------------
CONF_CONNECTION_TYPE = "connection_type"
CONF_RTU_OVER_TCP = "rtu_over_tcp"
CONF_SLAVE = "slave"
CONF_SERIAL_PORT = "serial_port"
CONF_BAUDRATE = "baudrate"

CONNECTION_TCP = "tcp"
CONNECTION_SERIAL = "serial"

# --- Options -----------------------------------------------------------------
CONF_SCAN_INTERVAL = "scan_interval"
CONF_ENABLE_WRITES = "enable_writes"
CONF_BATTERY_COUNT = "battery_count"

# --- Defaults ----------------------------------------------------------------
DEFAULT_NAME = "Fortress Inverter"
DEFAULT_PORT = 502
DEFAULT_SLAVE = 1
DEFAULT_BAUDRATE = 19200
DEFAULT_SCAN_INTERVAL = 15  # seconds, input registers + batteries
MIN_SCAN_INTERVAL = 5
MAX_SCAN_INTERVAL = 300
DEFAULT_BATTERY_COUNT = 0  # 0 = auto-detect

# Settings (holding registers) change rarely, so they are polled less often.
HOLDING_POLL_INTERVAL = 60  # seconds

# Pause between consecutive Modbus requests. RS485 gateways and the inverter's
# own UART are slow and drop frames when hammered back-to-back.
REQUEST_DELAY = 0.05  # seconds
REQUEST_TIMEOUT = 4.0  # seconds
REQUEST_RETRIES = 1

# A register block the inverter keeps rejecting is retried this rarely.
BLOCK_RETRY_INTERVAL = 1800  # seconds
BLOCK_FAILURES_BEFORE_BACKOFF = 3
# Data from a block that has been failing this long is dropped (entities
# become "unavailable" instead of showing stale numbers forever).
STALE_AFTER = 300  # seconds

# Battery data lives in input registers 5000 + 30 * index.
BATTERY_BASE_ADDRESS = 5000
BATTERY_BLOCK_SIZE = 30
MAX_BATTERIES = 8
BATTERY_MARKER = 0xC002

SERVICE_READ_REGISTERS = "read_registers"

# --- Lookup tables -----------------------------------------------------------
INVERTER_STATUS_CODES: dict[int, str] = {
    0x00: "Standby",
    0x01: "Fault",
    0x02: "Programming",
    0x04: "On-grid: PV",
    0x08: "PV charge",
    0x0C: "On-grid: PV charge",
    0x10: "On-grid: battery",
    0x14: "On-grid: PV + battery",
    0x20: "AC charge",
    0x28: "PV + AC charge",
    0x40: "Off-grid: battery",
    0x80: "Off-grid: PV",
    0x88: "Off-grid: PV charge",
    0xC0: "Off-grid: PV + battery",
}

AC_INPUT_TYPES: dict[int, str] = {0: "Grid", 1: "Generator"}

FAULT_CODES: dict[int, str] = {
    1 << 0: "Internal communication fault 1",
    1 << 1: "Model fault",
    1 << 8: "Parallel CAN communication lost",
    1 << 9: "Master unit lost in parallel system",
    1 << 10: "Multiple master units in parallel system",
    1 << 11: "AC input inconsistent in parallel system",
    1 << 12: "UPS short",
    1 << 13: "Reverse current on UPS output",
    1 << 14: "BUS short",
    1 << 15: "Grid phases inconsistent in 3-phase parallel system",
    1 << 16: "Relay check fault",
    1 << 17: "Internal communication fault 2",
    1 << 18: "Internal communication fault 3",
    1 << 19: "BUS voltage high",
    1 << 20: "Inverter connection fault",
    1 << 21: "PV voltage high",
    1 << 22: "Over-current protection",
    1 << 23: "Neutral fault",
    1 << 24: "PV short",
    1 << 25: "Radiator temperature out of range",
    1 << 26: "Internal fault",
    1 << 27: "Sample inconsistent between main and redundant CPU",
    1 << 31: "Internal communication fault 4",
}

WARNING_CODES: dict[int, str] = {
    1 << 0: "Battery communication failure",
    1 << 1: "AFCI communication failure",
    1 << 2: "AFCI high",
    1 << 3: "Meter communication failure",
    1 << 4: "Charge and discharge both forbidden by battery",
    1 << 5: "Auto test failed",
    1 << 7: "LCD communication failure",
    1 << 8: "Firmware version mismatch",
    1 << 9: "Fan stuck",
    1 << 11: "Parallel number out of range",
    1 << 15: "Battery reverse connection",
    1 << 16: "Grid power outage",
    1 << 17: "Grid voltage out of range",
    1 << 18: "Grid frequency out of range",
    1 << 20: "PV insulation low",
    1 << 21: "Leakage current high",
    1 << 22: "DCI high",
    1 << 23: "PV short",
    1 << 25: "Battery voltage high",
    1 << 26: "Battery voltage low",
    1 << 27: "Battery open circuit",
    1 << 28: "Inverter overload",
    1 << 29: "Inverter voltage high",
    1 << 30: "Meter reverse connection",
    1 << 31: "DC voltage high",
}


def decode_bitmask(value: int, table: dict[int, str]) -> str:
    """Turn a fault/warning bitmask into readable text."""
    if not value:
        return "None"
    names = [text for bit, text in table.items() if value & bit]
    unknown = value & ~sum(table)
    if unknown:
        names.append(f"Unknown (0x{unknown:08X})")
    # HA limits a state to 255 characters.
    return "; ".join(names)[:255]
