"""Start / end of the car's charge schedule windows (row 24 ⏸).

The car (China market) applies its schedule in **China time, UTC+8** — checked live on
2026-11-28: a window 21:22 (Kyiv) did not start, 03:26 started at 21:26:16 Kyiv. The cloud
stores and returns the car's clock (``HH:mm:ss``). These entities show and take the time in
Home Assistant's time zone and convert both ways (DST-aware, on today's date).
"""

from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import ZeekrConfigEntry
from . import values as v
from .coordinator import ZeekrCoordinator
from .entity import ZeekrControlEntity

PARALLEL_UPDATES = 0

FIELDS = {"start": "startTime", "end": "endTime"}
CAR_TZ = ZoneInfo("Asia/Shanghai")


def car_to_local(value: time | None) -> time | None:
    """Car clock (UTC+8) -> HA time zone, on today's date."""
    if value is None:
        return None
    today = dt_util.now(CAR_TZ).date()
    moment = datetime.combine(today, value, tzinfo=CAR_TZ)
    return dt_util.as_local(moment).time().replace(tzinfo=None)


def local_to_car(value: time) -> time:
    today = dt_util.now().date()
    moment = datetime.combine(today, value, tzinfo=dt_util.get_default_time_zone())
    return moment.astimezone(CAR_TZ).time().replace(tzinfo=None)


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
                         lambda d: car_to_local(_parse(v.booking_time(d, window, field))))
        self._window, self._field, self._which = window, field, which

    @property
    def native_value(self) -> time | None:
        return self.shown()

    async def async_set_value(self, value: time) -> None:
        local = value.replace(second=0, microsecond=0)
        text = local_to_car(local).strftime("%H:%M:%S")
        self.send_booking({(self._window, self._field): text},
                          f"Charge schedule {self._window} {self._which} "
                          f"{local.strftime('%H:%M')} (car {text[:5]} UTC+8)", local)
