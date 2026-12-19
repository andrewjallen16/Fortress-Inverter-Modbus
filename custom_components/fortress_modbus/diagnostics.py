"""Diagnostics download."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import FortressConfigEntry

REDACT = {"host", "serial_port", "serial", "name"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: FortressConfigEntry) -> dict[str, Any]:
    coordinator = entry.runtime_data
    data = {k: v for k, v in (coordinator.data or {}).items() if not k.endswith("_serial")}
    return {
        "entry": async_redact_data({**entry.data}, REDACT),
        "options": dict(entry.options),
        "polling": coordinator.diagnostics(),
        "data": data,
    }
