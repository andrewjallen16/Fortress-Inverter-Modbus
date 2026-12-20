"""Sensors: live inverter values, calculated totals and per-battery data."""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfApparentPower,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import FortressConfigEntry
from .entity import FortressEntity

DIAG = EntityCategory.DIAGNOSTIC
MEASURE = SensorStateClass.MEASUREMENT
TOTAL = SensorStateClass.TOTAL_INCREASING


@dataclass(frozen=True, kw_only=True)
class FortressSensorDescription(SensorEntityDescription):
    """Sensor description; ``key`` is the coordinator data key."""


def _s(key, name, unit=None, dc=None, sc=MEASURE, *, cat=None, on=True, prec=None, icon=None):
    return FortressSensorDescription(
        key=key,
        name=name,
        native_unit_of_measurement=unit,
        device_class=dc,
        state_class=sc,
        entity_category=cat,
        entity_registry_enabled_default=on,
        suggested_display_precision=prec,
        icon=icon,
    )


W, VA, V, A, HZ = (
    UnitOfPower.WATT,
    UnitOfApparentPower.VOLT_AMPERE,
    UnitOfElectricPotential.VOLT,
    UnitOfElectricCurrent.AMPERE,
    UnitOfFrequency.HERTZ,
)
KWH, C = UnitOfEnergy.KILO_WATT_HOUR, UnitOfTemperature.CELSIUS
POWER, ENERGY = SensorDeviceClass.POWER, SensorDeviceClass.ENERGY
VOLT, CURR, TEMP = SensorDeviceClass.VOLTAGE, SensorDeviceClass.CURRENT, SensorDeviceClass.TEMPERATURE


def _energy(key, name, *, on=True):
    return _s(key, name, KWH, ENERGY, TOTAL, on=on, prec=1)


INVERTER_SENSORS: tuple[FortressSensorDescription, ...] = (
    # --- status ---------------------------------------------------------------
    _s("status", "Status", sc=None, icon="mdi:solar-power"),
    _s("fault", "Fault", sc=None, cat=DIAG, icon="mdi:alert-octagon"),
    _s("warning", "Warning", sc=None, cat=DIAG, icon="mdi:alert"),
    _s("ac_input", "AC input type", sc=None, cat=DIAG, on=False),
    # --- power ----------------------------------------------------------------
    _s("pv_power", "Solar power", W, POWER, prec=0),
    _s("pv1_power", "Solar power PV1", W, POWER, prec=0),
    _s("pv2_power", "Solar power PV2", W, POWER, prec=0),
    _s("pv3_power", "Solar power PV3", W, POWER, on=False, prec=0),
    _s("battery_power", "Battery power", W, POWER, prec=0, icon="mdi:battery-charging"),
    _s("battery_charge_power", "Battery charge power", W, POWER, prec=0),
    _s("battery_discharge_power", "Battery discharge power", W, POWER, prec=0),
    _s("grid_power", "Grid power", W, POWER, prec=0, icon="mdi:transmission-tower"),
    _s("grid_import_power", "Grid import power", W, POWER, prec=0),
    _s("grid_export_power", "Grid export power", W, POWER, prec=0),
    _s("load_power", "Load power", W, POWER, prec=0, icon="mdi:home-lightning-bolt"),
    _s("inverter_power", "Inverter power", W, POWER, prec=0),
    _s("ac_charge_power", "AC charge power", W, POWER, prec=0),
    _s("eps_power", "Backup output power", W, POWER, prec=0),
    _s("eps_apparent_power", "Backup output apparent power", VA, SensorDeviceClass.APPARENT_POWER, on=False, prec=0),
    _s("eps_l1n_power", "Backup output L1 power", W, POWER, on=False, prec=0),
    _s("eps_l2n_power", "Backup output L2 power", W, POWER, on=False, prec=0),
    _s("grid_import_power_l1n", "Grid import power L1", W, POWER, on=False, prec=0),
    _s("grid_import_power_l2n", "Grid import power L2", W, POWER, on=False, prec=0),
    _s("grid_export_power_l1n", "Grid export power L1", W, POWER, on=False, prec=0),
    _s("grid_export_power_l2n", "Grid export power L2", W, POWER, on=False, prec=0),
    _s("inverter_power_l1n", "Inverter power L1", W, POWER, on=False, prec=0),
    _s("inverter_power_l2n", "Inverter power L2", W, POWER, on=False, prec=0),
    _s("ac_charge_power_l1n", "AC charge power L1", W, POWER, on=False, prec=0),
    _s("ac_charge_power_l2n", "AC charge power L2", W, POWER, on=False, prec=0),
    _s("generator_power", "Generator power", W, POWER, on=False, prec=0),
    _s("ac_coupled_power", "AC-coupled solar power", W, POWER, on=False, prec=0),
    # --- voltage / current / frequency ---------------------------------------
    _s("pv1_voltage", "Solar voltage PV1", V, VOLT, prec=1),
    _s("pv2_voltage", "Solar voltage PV2", V, VOLT, prec=1),
    _s("pv3_voltage", "Solar voltage PV3", V, VOLT, on=False, prec=1),
    _s("battery_voltage", "Battery voltage", V, VOLT, prec=1),
    _s("grid_voltage_r", "Grid voltage", V, VOLT, prec=1),
    _s("grid_voltage_s", "Grid voltage S", V, VOLT, cat=DIAG, on=False, prec=1),
    _s("grid_voltage_t", "Grid voltage T", V, VOLT, cat=DIAG, on=False, prec=1),
    _s("eps_voltage_r", "Backup output voltage", V, VOLT, on=False, prec=1),
    _s("eps_voltage_s", "Backup output voltage S", V, VOLT, cat=DIAG, on=False, prec=1),
    _s("eps_voltage_t", "Backup output voltage T", V, VOLT, cat=DIAG, on=False, prec=1),
    _s("eps_l1n_voltage", "Backup output L1-N voltage", V, VOLT, on=False, prec=1),
    _s("eps_l2n_voltage", "Backup output L2-N voltage", V, VOLT, on=False, prec=1),
    _s("generator_voltage", "Generator voltage", V, VOLT, on=False, prec=1),
    _s("bus1_voltage", "Bus 1 voltage", V, VOLT, cat=DIAG, on=False, prec=1),
    _s("bus2_voltage", "Bus 2 voltage", V, VOLT, cat=DIAG, on=False, prec=1),
    _s("bus_p_voltage", "Bus P voltage", V, VOLT, cat=DIAG, on=False, prec=1),
    _s("grid_voltage_l1n", "Grid voltage L1-N", V, VOLT, prec=1),
    _s("grid_voltage_l2n", "Grid voltage L2-N", V, VOLT, prec=1),
    _s("generator_voltage_l1n", "Generator voltage L1-N", V, VOLT, cat=DIAG, on=False, prec=1),
    _s("generator_voltage_l2n", "Generator voltage L2-N", V, VOLT, cat=DIAG, on=False, prec=1),
    _s("inverter_current", "Inverter current", A, CURR, cat=DIAG, on=False, prec=2),
    _s("grid_frequency", "Grid frequency", HZ, SensorDeviceClass.FREQUENCY, prec=2),
    _s("eps_frequency", "Backup output frequency", HZ, SensorDeviceClass.FREQUENCY, cat=DIAG, on=False, prec=2),
    _s("generator_frequency", "Generator frequency", HZ, SensorDeviceClass.FREQUENCY, cat=DIAG, on=False, prec=2),
    _s("power_factor", "Power factor", None, SensorDeviceClass.POWER_FACTOR, cat=DIAG, on=False, prec=3),
    # --- battery (as seen by the inverter) -----------------------------------
    _s("battery_soc", "Battery state of charge", PERCENTAGE, SensorDeviceClass.BATTERY, prec=0),
    _s("battery_soh", "Battery state of health", PERCENTAGE, None, cat=DIAG, prec=0, icon="mdi:battery-heart-variant"),
    _s("bms_current", "Battery current", A, CURR, prec=1),
    _s("bms_cycle_count", "Battery cycle count", None, None, TOTAL, cat=DIAG, on=False, icon="mdi:battery-sync"),
    _s("bms_max_cell_voltage", "Battery max cell voltage", V, VOLT, cat=DIAG, on=False, prec=3),
    _s("bms_min_cell_voltage", "Battery min cell voltage", V, VOLT, cat=DIAG, on=False, prec=3),
    _s("bms_max_cell_temperature", "Battery max cell temperature", C, TEMP, cat=DIAG, on=False, prec=1),
    _s("bms_min_cell_temperature", "Battery min cell temperature", C, TEMP, cat=DIAG, on=False, prec=1),
    _s("bms_max_charge_current", "BMS max charge current", A, CURR, cat=DIAG, on=False, prec=1),
    _s("bms_max_discharge_current", "BMS max discharge current", A, CURR, cat=DIAG, on=False, prec=1),
    _s("bms_charge_voltage_ref", "BMS charge voltage", V, VOLT, cat=DIAG, on=False, prec=1),
    _s("bms_discharge_cutoff_voltage", "BMS discharge cut-off voltage", V, VOLT, cat=DIAG, on=False, prec=1),
    _s("battery_parallel_count", "Batteries in parallel", None, None, None, cat=DIAG, on=False),
    _s("battery_capacity_ah", "Battery capacity", "Ah", None, None, cat=DIAG, on=False),
    # --- temperatures ---------------------------------------------------------
    _s("temperature_inner", "Inverter temperature", C, TEMP, cat=DIAG, prec=0),
    _s("temperature_radiator_1", "Heatsink temperature 1", C, TEMP, cat=DIAG, on=False, prec=0),
    _s("temperature_radiator_2", "Heatsink temperature 2", C, TEMP, cat=DIAG, on=False, prec=0),
    _s("temperature_battery", "Battery temperature (inverter probe)", C, TEMP, cat=DIAG, on=False, prec=0),
    # --- energy: today --------------------------------------------------------
    _energy("pv_energy_today", "Solar energy today"),
    _energy("pv1_energy_today", "Solar energy today PV1", on=False),
    _energy("pv2_energy_today", "Solar energy today PV2", on=False),
    _energy("pv3_energy_today", "Solar energy today PV3", on=False),
    _energy("battery_charge_energy_today", "Battery charge energy today"),
    _energy("battery_discharge_energy_today", "Battery discharge energy today"),
    _energy("grid_import_energy_today", "Grid import energy today"),
    _energy("grid_export_energy_today", "Grid export energy today"),
    _energy("load_energy_today", "Load energy today"),
    _energy("inverter_energy_today", "Inverter energy today", on=False),
    _energy("ac_charge_energy_today", "AC charge energy today", on=False),
    _energy("eps_energy_today", "Backup output energy today", on=False),
    _energy("generator_energy_today", "Generator energy today", on=False),
    # --- energy: lifetime -----------------------------------------------------
    _energy("pv_energy_total", "Solar energy total"),
    _energy("pv1_energy_total", "Energy cumulative PV1"),
    _energy("pv2_energy_total", "Energy cumulative PV2"),
    _energy("pv3_energy_total", "Energy cumulative PV3"),
    _energy("battery_charge_energy_total", "Battery charge energy total"),
    _energy("battery_discharge_energy_total", "Battery discharge energy total"),
    _energy("grid_import_energy_total", "Grid import energy total"),
    _energy("grid_export_energy_total", "Grid export energy total"),
    _energy("load_energy_total", "Load energy total"),
    _energy("inverter_energy_total", "Inverter energy total", on=False),
    _energy("ac_charge_energy_total", "AC charge energy total", on=False),
    _energy("eps_energy_total", "Backup output energy total", on=False),
    _energy("generator_energy_total", "Generator energy total", on=False),
    # --- misc -----------------------------------------------------------------
    _s("runtime_days", "Uptime", UnitOfTime.DAYS, SensorDeviceClass.DURATION, None, cat=DIAG, on=False, prec=1),
    # --- current settings, read back for reference ---------------------------
    _s("charge_voltage_ref", "Setting: charge voltage", V, VOLT, None, cat=DIAG, on=False, prec=1),
    _s("discharge_cutoff_voltage", "Setting: discharge cut-off voltage", V, VOLT, None, cat=DIAG, on=False, prec=1),
    _s("float_charge_voltage", "Setting: float voltage", V, VOLT, None, cat=DIAG, on=False, prec=1),
    _s("battery_low_soc", "Setting: battery low SOC", PERCENTAGE, None, None, cat=DIAG, on=False),
    _s("battery_low_back_soc", "Setting: battery low-back SOC", PERCENTAGE, None, None, cat=DIAG, on=False),
    _s("max_grid_input_power", "Setting: max grid input power", W, POWER, None, cat=DIAG, on=False),
    _s("output_priority", "Setting: output priority (raw)", None, None, None, cat=DIAG, on=False),
    _s("system_type", "Setting: system type (raw)", None, None, None, cat=DIAG, on=False),
)

# Raw diagnostic codes, handy when reporting a problem.
INVERTER_SENSORS += (
    _s("status_code", "Status code (raw)", None, None, None, cat=DIAG, on=False),
    _s("fault_code", "Fault code (raw)", None, None, None, cat=DIAG, on=False),
    _s("warning_code", "Warning code (raw)", None, None, None, cat=DIAG, on=False),
)

BATTERY_SENSORS: tuple[FortressSensorDescription, ...] = (
    _s("soc", "State of charge", PERCENTAGE, SensorDeviceClass.BATTERY, prec=0),
    _s("soh", "State of health", PERCENTAGE, None, cat=DIAG, prec=0, icon="mdi:battery-heart-variant"),
    _s("voltage", "Voltage", V, VOLT, prec=2),
    _s("current", "Current", A, CURR, prec=1),
    _s("power", "Power", W, POWER, prec=0),
    _s("remaining_capacity", "Remaining capacity", "Ah", None, prec=1),
    _s("capacity", "Capacity", "Ah", None, None, cat=DIAG, on=False),
    _s("cycle_count", "Cycle count", None, None, TOTAL, cat=DIAG, icon="mdi:battery-sync"),
    _s("max_cell_voltage", "Max cell voltage", V, VOLT, cat=DIAG, prec=3),
    _s("min_cell_voltage", "Min cell voltage", V, VOLT, cat=DIAG, prec=3),
    _s("cell_voltage_delta", "Cell voltage delta", V, VOLT, cat=DIAG, prec=3),
    _s("max_cell_temperature", "Max cell temperature", C, TEMP, cat=DIAG, prec=1),
    _s("min_cell_temperature", "Min cell temperature", C, TEMP, cat=DIAG, prec=1),
    # A temperature *difference* must not be unit-converted like a temperature.
    _s("cell_temperature_delta", "Cell temperature delta", C, None, cat=DIAG, on=False, prec=1),
    _s("max_charge_current", "Max charge current", A, CURR, cat=DIAG, on=False, prec=1),
    _s("max_discharge_current", "Max discharge current", A, CURR, cat=DIAG, on=False, prec=1),
    _s("firmware", "Firmware", None, None, None, cat=DIAG, on=False),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: FortressConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    entities: list[FortressSensor] = [
        FortressSensor(coordinator, desc, desc.key) for desc in INVERTER_SENSORS
    ]
    for number in range(1, coordinator.battery_count + 1):
        for desc in BATTERY_SENSORS:
            entities.append(
                FortressSensor(coordinator, desc, f"battery{number}_{desc.key}", battery=number)
            )
    async_add_entities(entities)


class FortressSensor(FortressEntity, SensorEntity):
    entity_description: FortressSensorDescription

    def __init__(self, coordinator, description, data_key, battery: int | None = None) -> None:
        super().__init__(coordinator, data_key, battery)
        self.entity_description = description

    @property
    def native_value(self):
        return self._value
