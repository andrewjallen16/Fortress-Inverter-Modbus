"""Fortress Power Modbus: local control of Fortress / LuxPower / EG4 hybrid inverters."""
from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ConfigEntryNotReady, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .client import FortressClient, FortressConnectionError, FortressRejectedError
from .const import DOMAIN, SERVICE_READ_REGISTERS
from .coordinator import FortressCoordinator
from .registers import HOLDING, INPUT

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.SWITCH, Platform.NUMBER, Platform.TIME]

type FortressConfigEntry = ConfigEntry[FortressCoordinator]

READ_SCHEMA = vol.Schema(
    {
        vol.Optional("entry_id"): cv.string,
        vol.Required("register_type"): vol.In([INPUT, HOLDING]),
        vol.Required("address"): vol.All(vol.Coerce(int), vol.Range(min=0, max=65535)),
        vol.Optional("count", default=1): vol.All(vol.Coerce(int), vol.Range(min=1, max=40)),
    }
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the debugging service once for the whole domain."""

    async def read_registers(call: ServiceCall) -> dict:
        entries = [
            e for e in hass.config_entries.async_entries(DOMAIN)
            if getattr(e, "runtime_data", None) is not None
            and (not call.data.get("entry_id") or e.entry_id == call.data["entry_id"])
        ]
        if not entries:
            raise ServiceValidationError("No loaded Fortress Modbus entry found")
        if len(entries) > 1:
            raise ServiceValidationError("Several inverters configured: pass entry_id")
        address, count = call.data["address"], call.data["count"]
        values = await entries[0].runtime_data.async_read_raw(call.data["register_type"], address, count)
        return {
            "register_type": call.data["register_type"],
            "start": address,
            "registers": {str(address + i): v for i, v in enumerate(values)},
        }

    hass.services.async_register(
        DOMAIN, SERVICE_READ_REGISTERS, read_registers,
        schema=READ_SCHEMA, supports_response=SupportsResponse.ONLY,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: FortressConfigEntry) -> bool:
    client = FortressClient({**entry.data})
    coordinator = FortressCoordinator(hass, entry, client)
    try:
        await coordinator.async_setup()
    except FortressConnectionError as err:
        await client.close()
        raise ConfigEntryNotReady(f"Cannot connect to inverter: {err}") from err
    except FortressRejectedError as err:
        await client.close()
        raise ConfigEntryNotReady(f"Inverter rejected the request: {err}") from err

    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(hass: HomeAssistant, entry: FortressConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: FortressConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.client.close()
    return unloaded
