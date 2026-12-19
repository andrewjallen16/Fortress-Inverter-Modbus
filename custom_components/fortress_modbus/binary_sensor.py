"""Binary sensors: grid availability and fault/warning flags."""
from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import FortressConfigEntry
from .entity import FortressEntity

# Below this the grid is considered down (split-phase L1-L2 is ~240 V).
GRID_PRESENT_MIN_VOLTS = 80

DESCRIPTIONS = (
    BinarySensorEntityDescription(key="grid_available", name="Grid available", device_class=BinarySensorDeviceClass.POWER),
    BinarySensorEntityDescription(key="fault_active", name="Fault active", device_class=BinarySensorDeviceClass.PROBLEM, entity_category=EntityCategory.DIAGNOSTIC),
    BinarySensorEntityDescription(key="warning_active", name="Warning active", device_class=BinarySensorDeviceClass.PROBLEM, entity_category=EntityCategory.DIAGNOSTIC),
)

_SOURCE = {"grid_available": "grid_voltage_r", "fault_active": "fault_code", "warning_active": "warning_code"}


async def async_setup_entry(hass: HomeAssistant, entry: FortressConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities(FortressBinarySensor(entry.runtime_data, d) for d in DESCRIPTIONS)


class FortressBinarySensor(FortressEntity, BinarySensorEntity):
    def __init__(self, coordinator, description) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def _value(self):
        return (self.coordinator.data or {}).get(_SOURCE[self._key])

    @property
    def is_on(self) -> bool | None:
        value = self._value
        if value is None:
            return None
        if self._key == "grid_available":
            return value >= GRID_PRESENT_MIN_VOLTS
        return value != 0
