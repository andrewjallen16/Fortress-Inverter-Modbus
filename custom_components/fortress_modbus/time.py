"""Time entities for the AC-charge and forced-discharge schedules."""
from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity, TimeEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import FortressConfigEntry
from .entity import FortressEntity
from .registers import FIELD_BY_KEY, decode_time, encode_time


def _descriptions():
    for prefix, label in (("ac_charge_slot", "AC charge"), ("forced_discharge_slot", "Forced discharge")):
        for n in (1, 2, 3):
            for part in ("start", "end"):
                yield TimeEntityDescription(
                    key=f"{prefix}_{n}_{part}",
                    name=f"{label} {part} time {n}",
                    entity_category=EntityCategory.CONFIG,
                    entity_registry_enabled_default=(n == 1),
                    icon="mdi:clock-start" if part == "start" else "mdi:clock-end",
                )


async def async_setup_entry(hass: HomeAssistant, entry: FortressConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities(FortressTime(entry.runtime_data, d) for d in _descriptions())


class FortressTime(FortressEntity, TimeEntity):
    def __init__(self, coordinator, description) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._field = FIELD_BY_KEY[description.key]

    @property
    def available(self) -> bool:
        return super().available and decode_time(self._value) is not None

    @property
    def native_value(self) -> time | None:
        parsed = decode_time(self._value)
        return None if parsed is None else time(*parsed)

    async def async_set_value(self, value: time) -> None:
        await self.coordinator.async_write_register(
            self._field.address, encode_time(value.hour, value.minute)
        )
