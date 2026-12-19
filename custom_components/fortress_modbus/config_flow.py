"""Config and options flow."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import callback

from .client import FortressClient, FortressConnectionError, FortressRejectedError
from .const import (
    CONF_BATTERY_COUNT,
    CONF_BAUDRATE,
    CONF_CONNECTION_TYPE,
    CONF_ENABLE_WRITES,
    CONF_RTU_OVER_TCP,
    CONF_SCAN_INTERVAL,
    CONF_SERIAL_PORT,
    CONF_SLAVE,
    CONNECTION_SERIAL,
    CONNECTION_TCP,
    DEFAULT_BATTERY_COUNT,
    DEFAULT_BAUDRATE,
    DEFAULT_NAME,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SLAVE,
    DOMAIN,
    MAX_BATTERIES,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .registers import CORE_BLOCK

_LOGGER = logging.getLogger(__name__)

TCP_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_NAME, default=DEFAULT_NAME): str,
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(int, vol.Range(min=1, max=65535)),
        vol.Required(CONF_SLAVE, default=DEFAULT_SLAVE): vol.All(int, vol.Range(min=1, max=247)),
        vol.Required(CONF_RTU_OVER_TCP, default=False): bool,
    }
)
SERIAL_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_NAME, default=DEFAULT_NAME): str,
        vol.Required(CONF_SERIAL_PORT): str,
        vol.Required(CONF_BAUDRATE, default=DEFAULT_BAUDRATE): vol.In([9600, 19200, 38400, 57600, 115200]),
        vol.Required(CONF_SLAVE, default=DEFAULT_SLAVE): vol.All(int, vol.Range(min=1, max=247)),
    }
)


async def _probe(data: dict[str, Any]) -> str | None:
    """Try to read the live-data block. Returns an error key or None."""
    client = FortressClient(data)
    try:
        await client.read(CORE_BLOCK.function, CORE_BLOCK.start, 10)
    except FortressConnectionError:
        return "cannot_connect"
    except FortressRejectedError:
        return "unsupported"
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Unexpected error while probing the inverter")
        return "unknown"
    finally:
        await client.close()
    return None


class FortressConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="user", menu_options=[CONNECTION_TCP, CONNECTION_SERIAL])

    async def async_step_tcp(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**user_input, CONF_CONNECTION_TYPE: CONNECTION_TCP}
            await self.async_set_unique_id(
                f"{user_input[CONF_HOST]}:{user_input[CONF_PORT]}:{user_input[CONF_SLAVE]}"
            )
            self._abort_if_unique_id_configured()
            if error := await _probe(data):
                errors["base"] = error
            else:
                return self.async_create_entry(title=user_input[CONF_NAME], data=data)
        return self.async_show_form(
            step_id="tcp",
            data_schema=self.add_suggested_values_to_schema(TCP_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_serial(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**user_input, CONF_CONNECTION_TYPE: CONNECTION_SERIAL}
            await self.async_set_unique_id(f"serial:{user_input[CONF_SERIAL_PORT]}:{user_input[CONF_SLAVE]}")
            self._abort_if_unique_id_configured()
            if error := await _probe(data):
                errors["base"] = error
            else:
                return self.async_create_entry(title=user_input[CONF_NAME], data=data)
        return self.async_show_form(
            step_id="serial",
            data_schema=self.add_suggested_values_to_schema(SERIAL_SCHEMA, user_input),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return FortressOptionsFlow()


class FortressOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        o = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(CONF_SCAN_INTERVAL, default=o.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)):
                    vol.All(int, vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL)),
                vol.Required(CONF_BATTERY_COUNT, default=o.get(CONF_BATTERY_COUNT, DEFAULT_BATTERY_COUNT)):
                    vol.All(int, vol.Range(min=0, max=MAX_BATTERIES)),
                vol.Required(CONF_ENABLE_WRITES, default=o.get(CONF_ENABLE_WRITES, False)): bool,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
