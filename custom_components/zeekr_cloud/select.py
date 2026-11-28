"""Selects: climate/heater duration (row 5, setting), seat heating ×4 (6), ventilation ×2 (7)."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import ZeekrConfigEntry
from . import controls as c
from . import values as v
from .const import DURATIONS
from .coordinator import ZeekrCoordinator
from .entity import ZeekrControlEntity, ZeekrEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: ZeekrConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    entities: list = []
    for coord in entry.runtime_data.coordinators.values():
        entities.append(Duration(coord))
        for seat, (pos, heat_field, vent_field) in v.SEATS.items():
            entities.append(SeatLevel(coord, "heat", seat, pos, heat_field))
            if vent_field:
                entities.append(SeatLevel(coord, "vent", seat, pos, vent_field))
    async_add_entities(entities)


class Duration(ZeekrEntity, SelectEntity, RestoreEntity):
    """Nothing is sent: ``.duration`` of climate, seats and wheel (stored in HA)."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = [str(m) for m in DURATIONS]

    def __init__(self, coordinator: ZeekrCoordinator) -> None:
        super().__init__(coordinator, "climate_duration")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state in self._attr_options:
            self.coordinator.settings["duration"] = int(last.state)

    @property
    def current_option(self) -> str:
        return str(self.coordinator.settings["duration"])

    async def async_select_option(self, option: str) -> None:
        self.coordinator.settings["duration"] = int(option)
        self.async_write_ha_state()


class SeatLevel(ZeekrControlEntity, SelectEntity):
    """off / 1 / 2 / 3 → ``ZAF SH.<pos>`` / ``SV.<pos>`` (+ level, duration) or ``=false``."""

    _attr_options = v.LEVELS

    def __init__(self, coordinator: ZeekrCoordinator, kind: str, seat: str, pos: str,
                 field: str) -> None:
        super().__init__(coordinator, f"seat_{kind}_{seat}",
                         lambda d: v.seat_level(d, field))
        self._kind, self._seat, self._pos = kind, seat, pos

    @property
    def current_option(self) -> str | None:
        return self.shown()

    async def async_select_option(self, option: str) -> None:
        level = None if option == v.LEVEL_OFF else option
        duration = self.coordinator.settings["duration"]
        build = c.seat_heat if self._kind == "heat" else c.seat_vent
        what = "heating" if self._kind == "heat" else "ventilation"
        label = f"Seat {what} {self._seat.replace('_', ' ')}: {option}"
        self.send_zaf(build(self._pos, level, duration), label, option)
