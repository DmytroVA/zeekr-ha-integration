"""Start / end of the car's charge schedule windows (row 24 ⏸).

Times are sent as the car's schedule stores them (``HH:mm:ss``); which clock the car
applies them in (Kyiv or the car's China time) is checked live (I5).
"""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ZeekrConfigEntry
from . import values as v
from .coordinator import ZeekrCoordinator
from .entity import ZeekrControlEntity

PARALLEL_UPDATES = 0

FIELDS = {"start": "startTime", "end": "endTime"}


async def async_setup_entry(hass: HomeAssistant, entry: ZeekrConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(
        BookingTime(coord, window, which)
        for coord in entry.runtime_data.coordinators.values()
        for window in (1, 2) for which in FIELDS)


def _parse(value: str | None) -> time | None:
    try:
        return time.fromisoformat(value) if value else None
    except ValueError:
        return None


class BookingTime(ZeekrControlEntity, TimeEntity):

    def __init__(self, coordinator: ZeekrCoordinator, window: int, which: str) -> None:
        field = FIELDS[which]
        super().__init__(coordinator, f"charge_schedule_{window}_{which}",
                         lambda d: _parse(v.booking_time(d, window, field)))
        self._window, self._field, self._which = window, field, which

    @property
    def native_value(self) -> time | None:
        return self.shown()

    async def async_set_value(self, value: time) -> None:
        text = value.replace(second=0, microsecond=0).strftime("%H:%M:%S")
        self.send_booking({(self._window, self._field): text},
                          f"Charge schedule {self._window} {self._which} {text[:5]}",
                          value.replace(second=0, microsecond=0))
