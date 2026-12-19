"""Shared entity base class."""
from __future__ import annotations

from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import FortressCoordinator


class FortressEntity(CoordinatorEntity[FortressCoordinator]):
    """An entity backed by one key of the coordinator's data."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: FortressCoordinator, key: str, battery: int | None = None) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{key}"
        self._attr_device_info = coordinator.device_info(battery)

    @property
    def _value(self):
        return (self.coordinator.data or {}).get(self._key)

    @property
    def available(self) -> bool:
        return super().available and self._value is not None
