"""Numbers: climate temperature (row 4, setting), charge limit (20), V2L discharge limit (22)."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode, RestoreNumber
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ZeekrConfigEntry
from . import controls as c
from . import values as v
from .const import (
    CHARGE_LIMIT_MIN,
    CLIMATE_TEMP_MAX,
    CLIMATE_TEMP_MIN,
    CLIMATE_TEMP_STEP,
    DISCHARGE_LIMIT_MAX,
    DISCHARGE_LIMIT_MIN,
)
from .coordinator import ZeekrCoordinator
from .entity import ZeekrControlEntity, ZeekrEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: ZeekrConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    entities: list = []
    for coord in entry.runtime_data.coordinators.values():
        entities += [ClimateTemp(coord), ChargeLimit(coord), DischargeLimit(coord)]
    async_add_entities(entities)


class ClimateTemp(ZeekrEntity, RestoreNumber):
    """Launch setting (stored in HA). Sends ``ZAF AC`` only while the climate runs."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = CLIMATE_TEMP_MIN
    _attr_native_max_value = CLIMATE_TEMP_MAX
    _attr_native_step = CLIMATE_TEMP_STEP
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: ZeekrCoordinator) -> None:
        super().__init__(coordinator, "climate_temp")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None and \
                CLIMATE_TEMP_MIN <= last.native_value <= CLIMATE_TEMP_MAX:
            self.coordinator.settings["temp"] = float(last.native_value)

    @property
    def native_value(self) -> float:
        return self.coordinator.settings["temp"]

    async def async_set_native_value(self, value: float) -> None:
        self.coordinator.settings["temp"] = value
        self.async_write_ha_state()
        data = self.coordinator.data
        if data is not None and v.climate_on(data):
            self.coordinator.commands.submit_zaf(
                c.climate(True, value, self.coordinator.settings["duration"]),
                f"Climate temperature {value:.1f} °C")


class _Limit(ZeekrControlEntity, NumberEntity):
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self) -> float | None:
        return self.shown()


class ChargeLimit(_Limit):
    _attr_native_min_value = CHARGE_LIMIT_MIN     # SetSocDialog: 50–100
    _attr_native_max_value = 100

    def __init__(self, coordinator: ZeekrCoordinator) -> None:
        super().__init__(coordinator, "charge_limit", lambda d: v.limit(d.soc))

    async def async_set_native_value(self, value: float) -> None:
        self.send(c.charge_limit(int(value)), float(int(value)))


class DischargeLimit(_Limit):
    """⏸ not verified live; the app has no dialog for it — range is our choice."""

    _attr_native_min_value = DISCHARGE_LIMIT_MIN
    _attr_native_max_value = DISCHARGE_LIMIT_MAX
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: ZeekrCoordinator) -> None:
        super().__init__(coordinator, "discharge_limit", lambda d: v.limit(d.dsoc))

    async def async_set_native_value(self, value: float) -> None:
        self.send(c.discharge_limit(int(value)), float(int(value)))
