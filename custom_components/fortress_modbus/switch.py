"""Switches for the inverter's function-enable bits (register 21)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import FortressConfigEntry
from .entity import FortressEntity
from .registers import FIELD_BY_KEY

CFG = EntityCategory.CONFIG

DESCRIPTIONS = (
    SwitchEntityDescription(key="func_ac_charge", name="AC charge", icon="mdi:transmission-tower-import"),
    SwitchEntityDescription(key="func_forced_charge", name="Forced charge", icon="mdi:battery-arrow-up"),
    SwitchEntityDescription(key="func_forced_discharge", name="Forced discharge", icon="mdi:battery-arrow-down"),
    SwitchEntityDescription(key="func_feed_in_grid", name="Feed in to grid", entity_registry_enabled_default=False, entity_category=CFG),
    SwitchEntityDescription(key="func_eps", name="Backup (EPS) output", entity_registry_enabled_default=False, entity_category=CFG),
    SwitchEntityDescription(key="func_seamless_switch", name="Seamless switching", entity_registry_enabled_default=False, entity_category=CFG),
)


async def async_setup_entry(hass: HomeAssistant, entry: FortressConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities(FortressSwitch(entry.runtime_data, d) for d in DESCRIPTIONS)


class FortressSwitch(FortressEntity, SwitchEntity):
    def __init__(self, coordinator, description) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._field = FIELD_BY_KEY[description.key]

    @property
    def is_on(self) -> bool | None:
        value = self._value
        return None if value is None else bool(value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_function_bit(self._field.shift, True, self._field.address)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_function_bit(self._field.shift, False, self._field.address)
