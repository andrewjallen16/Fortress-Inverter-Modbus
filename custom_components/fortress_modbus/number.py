"""Number entities for the inverter's charge / discharge settings."""
from __future__ import annotations

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfElectricCurrent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import FortressConfigEntry
from .entity import FortressEntity
from .registers import FIELD_BY_KEY

CFG = EntityCategory.CONFIG


def _pct(key, name, *, on=True, icon=None, lo=0, hi=100):
    return NumberEntityDescription(
        key=key, name=name, native_min_value=lo, native_max_value=hi, native_step=1,
        native_unit_of_measurement=PERCENTAGE, mode=NumberMode.BOX, entity_category=CFG,
        entity_registry_enabled_default=on, icon=icon,
    )


def _amps(key, name):
    return NumberEntityDescription(
        key=key, name=name, native_min_value=0, native_max_value=140, native_step=1,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE, device_class=NumberDeviceClass.CURRENT,
        mode=NumberMode.BOX, entity_category=CFG, entity_registry_enabled_default=False,
    )


DESCRIPTIONS = (
    _pct("ac_charge_power_percent", "AC charge power", icon="mdi:transmission-tower-import"),
    _pct("ac_charge_soc_limit", "AC charge SOC limit", icon="mdi:battery-charging-high"),
    _pct("ac_charge_start_soc", "AC charge start SOC", on=False, hi=90),
    _pct("ac_charge_end_soc", "AC charge end SOC", on=False),
    _pct("charge_power_percent", "Charge power limit", on=False),
    _pct("discharge_power_percent", "Discharge power limit", on=False),
    _pct("forced_discharge_power_percent", "Forced discharge power", on=False),
    _pct("forced_discharge_stop_soc", "Forced discharge stop SOC", on=False),
    _pct("ongrid_discharge_cutoff_soc", "On-grid discharge cut-off SOC", icon="mdi:battery-arrow-down-outline", lo=10, hi=90),
    _pct("offgrid_discharge_cutoff_soc", "Off-grid discharge cut-off SOC", icon="mdi:battery-arrow-down-outline"),
    _amps("charge_current_limit", "Charge current limit"),
    _amps("discharge_current_limit", "Discharge current limit"),
)


async def async_setup_entry(hass: HomeAssistant, entry: FortressConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities(FortressNumber(entry.runtime_data, d) for d in DESCRIPTIONS)


class FortressNumber(FortressEntity, NumberEntity):
    def __init__(self, coordinator, description) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._field = FIELD_BY_KEY[description.key]

    @property
    def native_value(self) -> float | None:
        return self._value

    async def async_set_native_value(self, value: float) -> None:
        raw = round(value / self._field.scale)
        await self.coordinator.async_write_register(self._field.address, raw)
