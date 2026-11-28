"""Sensors (spec «Сутності — читання»)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from datetime import date, datetime
from decimal import Decimal

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergyDistance,
    UnitOfLength,
    UnitOfPower,
    UnitOfPressure,
    UnitOfSpeed,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import ExtraStoredData

from . import ZeekrConfigEntry
from . import values as v
from .coordinator import ZeekrCoordinator
from .entity import ZeekrEntity, ZeekrValueDescription, ZeekrValueEntity
from .values import BASIC, CLIMATE, EV, MAINT, RUNNING

PARALLEL_UPDATES = 0

# = UnitOfDensity.MICROGRAMS_PER_CUBIC_METER of newer HA (CONCENTRATION_… is deprecated, gone in 2027.8)
UG_PER_M3 = "μg/m³"

MEAS = SensorStateClass.MEASUREMENT


@dataclass(frozen=True, kw_only=True)
class ZeekrSensorDescription(ZeekrValueDescription, SensorEntityDescription):
    """Sensor of the status document."""


def _num(section: str, field: str):
    return lambda d: v.num(d, section, field)


def _raw(key: str, section: str, field: str) -> ZeekrSensorDescription:
    """Raw code whose meaning is unclear: disabled, diagnostic (spec «Сирі коди»)."""
    return ZeekrSensorDescription(
        key=key, value_fn=lambda d: v.raw(d, section, field),
        entity_category=EntityCategory.DIAGNOSTIC, entity_registry_enabled_default=False)


def _tyres() -> list[ZeekrSensorDescription]:
    out: list[ZeekrSensorDescription] = []
    for pos, suffix in v.POSITIONS.items():
        out.append(ZeekrSensorDescription(
            key=f"tyre_pressure_{pos}", value_fn=_num(MAINT, f"tyreStatus{suffix}"),
            device_class=SensorDeviceClass.PRESSURE, state_class=MEAS,
            native_unit_of_measurement=UnitOfPressure.KPA, suggested_display_precision=0))
        out.append(ZeekrSensorDescription(
            key=f"tyre_temp_{pos}", value_fn=_num(MAINT, f"tyreTemp{suffix}"),
            device_class=SensorDeviceClass.TEMPERATURE, state_class=MEAS,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            entity_registry_enabled_default=False))
    return out


def _windows() -> list[ZeekrSensorDescription]:
    return [ZeekrSensorDescription(
        key=f"window_{pos}", value_fn=lambda d, p=pos: v.window(d, p),
        attrs_fn=lambda d, p=pos: {"frameless_drop": v.frameless_drop(d, p)},
        native_unit_of_measurement=PERCENTAGE, state_class=MEAS,
        entity_registry_enabled_default=False) for pos in v.POSITIONS]


SENSORS: tuple[ZeekrSensorDescription, ...] = (
    # battery & charging
    ZeekrSensorDescription(
        key="battery", value_fn=lambda d: v.nonzero(v.num(d, EV, "chargeLevel")), keep_last=True,
        device_class=SensorDeviceClass.BATTERY, state_class=MEAS,
        native_unit_of_measurement=PERCENTAGE, suggested_display_precision=1),
    ZeekrSensorDescription(
        key="range", value_fn=lambda d: v.nonzero(v.num(d, EV, "distanceToEmptyOnBatteryOnly")),
        keep_last=True, device_class=SensorDeviceClass.DISTANCE, state_class=MEAS,
        native_unit_of_measurement=UnitOfLength.KILOMETERS, suggested_display_precision=0),
    ZeekrSensorDescription(
        key="charge_state", value_fn=v.charge_state, attrs_fn=v.charge_attrs,
        device_class=SensorDeviceClass.ENUM, options=v.CHARGE_STATES),
    ZeekrSensorDescription(
        key="charge_current", value_fn=_num(EV, "chargeIAct"),
        device_class=SensorDeviceClass.CURRENT, state_class=MEAS,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE, suggested_display_precision=1),
    ZeekrSensorDescription(
        key="charge_voltage", value_fn=_num(EV, "chargeUAct"),
        device_class=SensorDeviceClass.VOLTAGE, state_class=MEAS,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT, suggested_display_precision=0),
    ZeekrSensorDescription(
        key="charge_power", value_fn=lambda d: v.qrvs_num(d, "chargePower"),
        device_class=SensorDeviceClass.POWER, state_class=MEAS,
        native_unit_of_measurement=UnitOfPower.KILO_WATT, suggested_display_precision=1),
    ZeekrSensorDescription(
        key="charge_speed", value_fn=lambda d: v.qrvs_num(d, "chargeSpeed"),
        state_class=MEAS, native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        suggested_display_precision=0, entity_registry_enabled_default=False),
    ZeekrSensorDescription(
        key="time_to_full", value_fn=lambda d: v.minutes(v.num(d, EV, "timeToFullyCharged")),
        device_class=SensorDeviceClass.DURATION, native_unit_of_measurement=UnitOfTime.MINUTES),
    ZeekrSensorDescription(
        key="battery_cold", value_fn=v.battery_cold,
        device_class=SensorDeviceClass.ENUM, options=["normal", *v.BATTERY_COLD.values()]),
    ZeekrSensorDescription(
        key="dc_charger_voltage", value_fn=_num(EV, "dcChargePileUAct"),
        device_class=SensorDeviceClass.VOLTAGE, state_class=MEAS,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        entity_registry_enabled_default=False),
    ZeekrSensorDescription(
        key="dc_charger_current", value_fn=_num(EV, "dcChargePileIAct"),
        device_class=SensorDeviceClass.CURRENT, state_class=MEAS,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        entity_registry_enabled_default=False),
    # V2L
    ZeekrSensorDescription(
        key="v2l_voltage", value_fn=_num(EV, "disChargeUAct"),
        device_class=SensorDeviceClass.VOLTAGE, state_class=MEAS,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT, suggested_display_precision=0),
    ZeekrSensorDescription(
        key="v2l_current", value_fn=_num(EV, "disChargeIAct"),
        device_class=SensorDeviceClass.CURRENT, state_class=MEAS,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE, suggested_display_precision=1),
    ZeekrSensorDescription(
        key="v2l_power", value_fn=v.v2l_power,
        device_class=SensorDeviceClass.POWER, state_class=MEAS,
        native_unit_of_measurement=UnitOfPower.WATT, suggested_display_precision=0),
    ZeekrSensorDescription(
        key="v2l_time_left", value_fn=lambda d: v.minutes(v.num(d, EV, "timeToTargetDisCharged")),
        device_class=SensorDeviceClass.DURATION, native_unit_of_measurement=UnitOfTime.MINUTES),
    # body
    *_windows(),
    # climate & cabin
    ZeekrSensorDescription(
        key="interior_temp", value_fn=_num(CLIMATE, "interiorTemp"),
        attrs_fn=v.interior_temp_attrs,
        device_class=SensorDeviceClass.TEMPERATURE, state_class=MEAS,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS, suggested_display_precision=1),
    ZeekrSensorDescription(
        key="pm25", value_fn=_num("pollutionStatus", "interiorPM25"),
        device_class=SensorDeviceClass.PM25, state_class=MEAS,
        native_unit_of_measurement=UG_PER_M3),
    # driving & car state
    ZeekrSensorDescription(
        key="usage_mode", value_fn=v.usage_mode,
        attrs_fn=lambda d: {"code": v.code(d, BASIC, "usageMode")}),
    ZeekrSensorDescription(
        key="gear", value_fn=v.gear,
        device_class=SensorDeviceClass.ENUM, options=list(v.GEARS.values())),
    ZeekrSensorDescription(
        key="speed", value_fn=_num(BASIC, "speed"),
        device_class=SensorDeviceClass.SPEED, state_class=MEAS,
        native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR, suggested_display_precision=0),
    ZeekrSensorDescription(
        key="odometer", value_fn=_num(MAINT, "odometer"),
        device_class=SensorDeviceClass.DISTANCE, state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfLength.KILOMETERS, suggested_display_precision=0),
    ZeekrSensorDescription(
        # tripMeter2 = car screen «After parking» (resets after a long stop; 2026-11-28 photo)
        key="trip_b", value_fn=_num(RUNNING, "tripMeter2"),
        device_class=SensorDeviceClass.DISTANCE, state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfLength.KILOMETERS, suggested_display_precision=1),
    ZeekrSensorDescription(
        # tripMeter1 = car screen «Trip» (reset by hand)
        key="trip_a", value_fn=_num(RUNNING, "tripMeter1"),
        device_class=SensorDeviceClass.DISTANCE, state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfLength.KILOMETERS, suggested_display_precision=1),
    ZeekrSensorDescription(
        # = «After parking» driving consumption (kWh in motion / tripMeter2), not the total
        key="consumption", value_fn=_num(EV, "averPowerConsumption"),
        device_class=SensorDeviceClass.ENERGY_DISTANCE, state_class=MEAS,
        native_unit_of_measurement=UnitOfEnergyDistance.KILO_WATT_HOUR_PER_100_KM,
        suggested_display_precision=1),
    ZeekrSensorDescription(
        key="last_update", value_fn=lambda d: d.update_time,
        device_class=SensorDeviceClass.TIMESTAMP, entity_category=EntityCategory.DIAGNOSTIC),
    # maintenance
    *_tyres(),
    ZeekrSensorDescription(
        key="service_distance", value_fn=_num(MAINT, "distanceToService"),
        device_class=SensorDeviceClass.DISTANCE, state_class=MEAS,
        native_unit_of_measurement=UnitOfLength.KILOMETERS, suggested_display_precision=0),
    ZeekrSensorDescription(
        key="service_days", value_fn=_num(MAINT, "daysToService"),
        device_class=SensorDeviceClass.DURATION, native_unit_of_measurement=UnitOfTime.DAYS,
        suggested_display_precision=0),
    # raw codes
    _raw("raw_car_mode", BASIC, "carMode"),
    _raw("raw_engine_status", BASIC, "engineStatus"),
    _raw("raw_climate_active_status", CLIMATE, "activeStatus"),
    _raw("raw_state_of_charge", EV, "stateOfCharge"),
    _raw("raw_charge_sts", EV, "chargeSts"),
    _raw("raw_dc_charge_sts", EV, "dcChargeSts"),
    _raw("raw_hv_battery_htm_status", EV, "hvBatteryHTMStatus"),
    _raw("raw_hv_battery_optimize_flag", EV, "hvBatteryOptimizeFlag"),
    _raw("raw_brake_fluid_level", MAINT, "brakeFluidLevelStatus"),
    _raw("raw_coolant_level", RUNNING, "engineCoolantLevelStatus"),
    _raw("raw_washer_fluid_level", MAINT, "washerFluidLevelStatus"),
    _raw("raw_pm25_level", "pollutionStatus", "interiorPM25Level"),
    _raw("raw_power_mode", "temStatus", "powerMode"),
    _raw("raw_fragrance_active", CLIMATE, "fragActive"),
    ZeekrSensorDescription(
        key="raw_storage_box", value_fn=v.storage_box,
        entity_category=EntityCategory.DIAGNOSTIC, entity_registry_enabled_default=False),
)


async def async_setup_entry(hass: HomeAssistant, entry: ZeekrConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    entities: list[SensorEntity] = [
        ZeekrSensor(coordinator, description)
        for coordinator in entry.runtime_data.coordinators.values()
        for description in SENSORS]
    entities += [TripSinceCharge(c) for c in entry.runtime_data.coordinators.values()]
    async_add_entities(entities)


class ZeekrSensor(ZeekrValueEntity, RestoreSensor, SensorEntity):
    """Sensor; ``keep_last`` sensors also restore their value after a restart."""

    entity_description: ZeekrSensorDescription

    def __init__(self, coordinator: ZeekrCoordinator,
                 description: ZeekrSensorDescription) -> None:
        super().__init__(coordinator, description)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self.entity_description.keep_last and self._value is None:
            last = await self.async_get_last_sensor_data()
            if last is not None and last.native_value is not None:
                self._value = last.native_value

    @property
    def native_value(self) -> str | int | float | date | datetime | Decimal | None:
        return self._value


@dataclass
class _Baseline(ExtraStoredData):
    odometer: float | None

    def as_dict(self) -> dict[str, Any]:
        return {"odometer": self.odometer}


class TripSinceCharge(ZeekrEntity, RestoreSensor):
    """«After charging» of the car screen: the cloud has no field for it.

    = odometer − odometer when the charge cable was last plugged in (the baseline follows
    the odometer while a cable is in, so it is the value at unplugging). Kept across restarts.
    """

    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfLength.KILOMETERS
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: ZeekrCoordinator) -> None:
        super().__init__(coordinator, "trip_since_charge")
        self._baseline: float | None = None
        self._odometer: float | None = None
        self._read()

    def _read(self) -> None:
        data = self.coordinator.data
        if data is None or not data.status:
            return
        odo = v.num(data, MAINT, "odometer")
        if odo is None:
            return
        self._odometer = odo
        if v.plugged_in(data):
            self._baseline = odo

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._baseline is None and (extra := await self.async_get_last_extra_data()):
            self._baseline = extra.as_dict().get("odometer")
        if self._baseline is not None and self._odometer is not None:
            self.async_write_ha_state()

    @property
    def extra_restore_state_data(self) -> _Baseline:
        return _Baseline(self._baseline)

    @callback
    def _handle_coordinator_update(self) -> None:
        self._read()
        super()._handle_coordinator_update()

    @property
    def native_value(self) -> float | None:
        if self._baseline is None or self._odometer is None:
            return None
        return round(max(self._odometer - self._baseline, 0.0), 1)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"odometer_at_charge": self._baseline}
