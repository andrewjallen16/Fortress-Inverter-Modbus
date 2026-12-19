"""Data update coordinator: polls the inverter and performs writes."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import FortressClient, FortressConnectionError, FortressRejectedError
from .const import (
    BLOCK_FAILURES_BEFORE_BACKOFF,
    BLOCK_RETRY_INTERVAL,
    CONF_BATTERY_COUNT,
    CONF_ENABLE_WRITES,
    CONF_SCAN_INTERVAL,
    DEFAULT_BATTERY_COUNT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    HOLDING_POLL_INTERVAL,
    MANUFACTURER,
    MAX_BATTERIES,
    STALE_AFTER,
)
from .registers import (
    FIELD_BY_KEY,
    FUNCTION_REGISTER,
    HOLDING,
    HOLDING_BLOCKS,
    HOLDING_BY_ADDRESS,
    INPUT_BLOCKS,
    Block,
    battery_block,
    decode_battery,
    decode_block,
    decode_fields,
    derive,
)

_LOGGER = logging.getLogger(__name__)

# After this many failed polls in a row entities go "unavailable". Until then
# the last good values are kept, which hides one-off RS485 hiccups.
TOLERATED_FAILED_POLLS = 2
# A cumulative energy counter that jumps by more than this in one poll is
# treated as a corrupted read.
MAX_ENERGY_JUMP_KWH = 1000
# A suspicious value is accepted once it has been seen this many times in a row.
SUSPICIOUS_CONFIRMATIONS = 3


@dataclass
class _BlockHealth:
    failures: int = 0
    retry_at: float = 0.0
    last_ok: float | None = None
    keys: tuple[str, ...] = ()


class FortressCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Reads every register block independently and merges the results."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: FortressClient) -> None:
        scan = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            name=entry.title,
            config_entry=entry,
            update_interval=timedelta(seconds=scan),
        )
        self.client = client
        self.battery_count = 0
        self._raw: dict[str, Any] = {}
        self._health: dict[str, _BlockHealth] = {}
        self._pending: dict[str, tuple[float, int]] = {}
        self._next_holding = 0.0
        self._failed_polls = 0
        self._write_lock = asyncio.Lock()

    # ------------------------------------------------------------------ setup
    async def async_setup(self) -> None:
        """Connect and work out how many batteries report in."""
        await self.client.connect()
        self.battery_count = await self._detect_batteries()
        _LOGGER.info("%s: %d battery pack(s) reporting", self.name, self.battery_count)

    async def _detect_batteries(self) -> int:
        override = int(self.config_entry.options.get(CONF_BATTERY_COUNT, DEFAULT_BATTERY_COUNT))
        if override > 0:
            return min(override, MAX_BATTERIES)
        found = 0
        for index in range(MAX_BATTERIES):
            block = battery_block(index)
            try:
                regs = await self.client.read(block.function, block.start, block.count)
            except FortressRejectedError:
                break  # inverter has no such register range
            if decode_battery(regs) is None:
                break
            found += 1
        return found

    # ----------------------------------------------------------- device info
    def device_info(self, battery: int | None = None) -> DeviceInfo:
        entry = self.config_entry
        if battery is None:
            return DeviceInfo(
                identifiers={(DOMAIN, entry.entry_id)},
                name=entry.title,
                manufacturer=MANUFACTURER,
                model="Hybrid inverter (Modbus)",
            )
        serial = self._raw.get(f"battery{battery}_serial") or None
        return DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_battery_{battery}")},
            name=f"{entry.title} Battery {battery}",
            manufacturer=MANUFACTURER,
            model="Battery",
            serial_number=serial,
            via_device=(DOMAIN, entry.entry_id),
        )

    # --------------------------------------------------------------- polling
    async def _async_update_data(self) -> dict[str, Any]:
        now = time.monotonic()
        blocks: list[Block] = list(INPUT_BLOCKS)
        holding_due = now >= self._next_holding
        if holding_due:
            blocks += HOLDING_BLOCKS

        attempted = succeeded = 0
        try:
            for block in blocks:
                if not self._is_due(block.name, now):
                    continue
                attempted += 1
                succeeded += await self._read_block(block, now)
            for index in range(self.battery_count):
                attempted += 1
                succeeded += await self._read_battery(index, now)
        except FortressConnectionError as err:
            return self._handle_failed_poll(f"Cannot communicate with inverter: {err}")

        if attempted and not succeeded:
            return self._handle_failed_poll("Inverter rejected every request")

        self._failed_polls = 0
        if holding_due:
            self._next_holding = now + HOLDING_POLL_INTERVAL
        self._purge_stale(now)
        return self._build()

    def _handle_failed_poll(self, message: str) -> dict[str, Any]:
        self._failed_polls += 1
        if self._failed_polls <= TOLERATED_FAILED_POLLS and self.data:
            _LOGGER.debug("%s (poll %d, keeping last values)", message, self._failed_polls)
            return self.data
        raise UpdateFailed(message)

    def _is_due(self, name: str, now: float) -> bool:
        health = self._health.get(name)
        return health is None or now >= health.retry_at

    def _health_for(self, name: str) -> _BlockHealth:
        return self._health.setdefault(name, _BlockHealth())

    def _record_rejection(self, block: Block, now: float, err: FortressRejectedError) -> None:
        health = self._health_for(block.name)
        health.failures += 1
        if health.failures == BLOCK_FAILURES_BEFORE_BACKOFF:
            health.retry_at = now + BLOCK_RETRY_INTERVAL
            _LOGGER.warning(
                "Inverter does not answer %s registers %d-%d (%s); "
                "skipping them and retrying every %d minutes",
                block.function,
                block.start,
                block.start + block.count - 1,
                err,
                BLOCK_RETRY_INTERVAL // 60,
            )
        elif health.failures > BLOCK_FAILURES_BEFORE_BACKOFF:
            health.retry_at = now + BLOCK_RETRY_INTERVAL

    async def _read_block(self, block: Block, now: float) -> int:
        try:
            regs = await self.client.read(block.function, block.start, block.count)
        except FortressRejectedError as err:
            self._record_rejection(block, now, err)
            return 0
        health = self._health_for(block.name)
        health.failures, health.last_ok = 0, now
        decoded = decode_block(block, regs)
        health.keys = tuple(decoded)
        self._merge(decoded)
        return 1

    async def _read_battery(self, index: int, now: float) -> int:
        block = battery_block(index)
        number = index + 1
        try:
            regs = await self.client.read(block.function, block.start, block.count)
        except FortressRejectedError as err:
            self._record_rejection(block, now, err)
            return 0
        battery = decode_battery(regs)
        health = self._health_for(block.name)
        if battery is None:
            # Pack stopped reporting: drop its values so entities show unavailable.
            for key in health.keys:
                self._raw.pop(key, None)
            health.keys = ()
            return 1
        health.failures, health.last_ok = 0, now
        keys = {f"battery{number}_{k}": v for k, v in battery.items()}
        health.keys = tuple(keys)
        self._raw.update(keys)
        return 1

    def _merge(self, decoded: dict[str, Any]) -> None:
        for key, value in decoded.items():
            field = FIELD_BY_KEY.get(key)
            previous = self._raw.get(key)
            if (
                field is not None
                and field.monotonic
                and isinstance(previous, (int, float))
                and isinstance(value, (int, float))
                and (value < previous or value - previous > MAX_ENERGY_JUMP_KWH)
            ):
                last, count = self._pending.get(key, (None, 0))
                count = count + 1 if last == value else 1
                self._pending[key] = (value, count)
                if count < SUSPICIOUS_CONFIRMATIONS:
                    _LOGGER.debug("Ignoring suspicious %s reading %s (was %s)", key, value, previous)
                    continue
            self._pending.pop(key, None)
            self._raw[key] = value

    def _purge_stale(self, now: float) -> None:
        for name, health in self._health.items():
            if health.last_ok is not None and now - health.last_ok > STALE_AFTER and health.keys:
                _LOGGER.debug("Dropping stale values from %s", name)
                for key in health.keys:
                    self._raw.pop(key, None)
                health.keys = ()

    def _build(self) -> dict[str, Any]:
        data = dict(self._raw)
        derive(data)
        return data

    # ---------------------------------------------------------------- writes
    @property
    def writes_enabled(self) -> bool:
        return bool(self.config_entry.options.get(CONF_ENABLE_WRITES, False))

    def _require_writes(self) -> None:
        if not self.writes_enabled:
            raise HomeAssistantError(
                "Writing to the inverter is disabled. Turn on 'Allow changing inverter "
                "settings' in the integration options first."
            )

    async def _write_and_read_back(self, address: int, value: int) -> None:
        try:
            await self.client.write_register(address, value)
            regs = await self.client.read(HOLDING, address, 1)
        except FortressRejectedError as err:
            raise HomeAssistantError(f"The inverter rejected the new value ({err})") from err
        except FortressConnectionError as err:
            raise HomeAssistantError(f"Could not reach the inverter: {err}") from err
        if regs[0] != value:
            _LOGGER.warning(
                "Wrote %d to register %d but the inverter now reports %d", value, address, regs[0]
            )
        fields = HOLDING_BY_ADDRESS.get(address, ())
        self._merge(decode_fields(fields, address, regs))
        self.async_set_updated_data(self._build())

    async def async_write_register(self, address: int, value: int) -> None:
        """Write a whole register."""
        self._require_writes()
        if not 0 <= value <= 0xFFFF:
            raise HomeAssistantError(f"Value {value} does not fit in a register")
        async with self._write_lock:
            await self._write_and_read_back(address, value)

    async def async_set_function_bit(self, bit: int, on: bool, address: int = FUNCTION_REGISTER) -> None:
        """Flip one bit of a bit-field register without disturbing the others."""
        self._require_writes()
        async with self._write_lock:
            try:
                current = (await self.client.read(HOLDING, address, 1))[0]
            except (FortressConnectionError, FortressRejectedError) as err:
                raise HomeAssistantError(f"Could not read current setting: {err}") from err
            new = (current | (1 << bit)) if on else (current & ~(1 << bit) & 0xFFFF)
            if new == current:
                self._merge(decode_fields(HOLDING_BY_ADDRESS.get(address, ()), address, [current]))
                self.async_set_updated_data(self._build())
                return
            await self._write_and_read_back(address, new)

    # --------------------------------------------------------------- helpers
    async def async_read_raw(self, function: str, address: int, count: int) -> list[int]:
        """Read arbitrary registers (used by the read_registers service)."""
        try:
            return await self.client.read(function, address, count)
        except (FortressConnectionError, FortressRejectedError) as err:
            raise HomeAssistantError(str(err)) from err

    def diagnostics(self) -> dict[str, Any]:
        now = time.monotonic()
        return {
            "battery_count": self.battery_count,
            "failed_polls": self._failed_polls,
            "blocks": {
                name: {
                    "failures": h.failures,
                    "skipped_for_s": max(0, round(h.retry_at - now)),
                    "last_ok_s_ago": None if h.last_ok is None else round(now - h.last_ok),
                }
                for name, h in self._health.items()
            },
        }
