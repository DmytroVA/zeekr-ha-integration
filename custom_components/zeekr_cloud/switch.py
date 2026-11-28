"""Switches (spec rows 3, 8, 9, 17, 18, 19, 21). State = the car's status field."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ZeekrConfigEntry
from . import controls as c
from . import values as v
from .commands import Command
from .coordinator import ZeekrCoordinator, ZeekrData
from .entity import ZeekrControlEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class ZeekrSwitchDescription(SwitchEntityDescription):
    state_fn: Callable[[ZeekrData], bool | None]
    # (coordinator, on) -> command | ZAF zones
    command: Callable[[ZeekrCoordinator, bool], Command] | None = None
    zaf: Callable[[ZeekrCoordinator, bool], c.Zones] | None = None
    label: tuple[str, str] = ("", "")          # (on, off) for ZAF logbook lines
    available_fn: Callable[[ZeekrData], bool] | None = None


def _climate(coord: ZeekrCoordinator, on: bool) -> c.Zones:
    return c.climate(on, coord.settings["temp"], coord.settings["duration"])


SWITCHES: tuple[ZeekrSwitchDescription, ...] = (
    ZeekrSwitchDescription(
        key="climate", state_fn=v.climate_on, zaf=_climate,
        label=("Climate on", "Climate off")),
    ZeekrSwitchDescription(
        key="wheel_heat", state_fn=v.wheel_heat,
        zaf=lambda coord, on: c.wheel_heat(on, coord.settings["duration"]),
        label=("Steering wheel heating on", "Steering wheel heating off")),
    ZeekrSwitchDescription(
        key="defrost", state_fn=v.defrost, zaf=lambda coord, on: c.defrost(on),
        label=("Windscreen defrost on", "Windscreen defrost off")),
    ZeekrSwitchDescription(
        key="sentry", state_fn=v.sentry, command=lambda coord, on: c.sentry(on)),
    ZeekrSwitchDescription(
        key="battery_heat", state_fn=v.battery_heat,
        command=lambda coord, on: c.battery_heat(on)),
    ZeekrSwitchDescription(
        key="charging", state_fn=lambda d: v.charging(d) if d.status else None,
        command=lambda coord, on: c.charging(on), available_fn=v.plugged_in),
    ZeekrSwitchDescription(
        key="v2l", state_fn=lambda d: v.v2l_active(d) if d.status else None,
        command=lambda coord, on: c.v2l(on), available_fn=v.v2l_adapter),
)


async def async_setup_entry(hass: HomeAssistant, entry: ZeekrConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    entities: list[SwitchEntity] = [
        ZeekrSwitch(coordinator, description)
        for coordinator in entry.runtime_data.coordinators.values()
        for description in SWITCHES]
    for coordinator in entry.runtime_data.coordinators.values():
        entities += [BookingWindow(coordinator, 1), BookingWindow(coordinator, 2),
                     BookingToLimit(coordinator)]
    async_add_entities(entities)


class BookingWindow(ZeekrControlEntity, SwitchEntity):
    """Rows 23 ⏸: window i of the car's charge schedule on/off (ZAZ, whole schedule)."""

    def __init__(self, coordinator: ZeekrCoordinator, window: int) -> None:
        super().__init__(coordinator, f"charge_schedule_{window}",
                         lambda d: v.booking_on(d, window))
        self._window = window

    @property
    def is_on(self) -> bool | None:
        return self.shown()

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        data = self.coordinator.data
        if data is None:
            return None
        from .time import _parse, car_to_local  # noqa: PLC0415
        out = {}
        for key, fld in (("start", "startTime"), ("end", "endTime")):
            local = car_to_local(_parse(v.booking_time(data, self._window, fld)))
            out[key] = local.strftime("%H:%M") if local else None
            out[f"{key}_car_utc8"] = v.booking_time(data, self._window, fld)
        return out

    def _set(self, on: bool) -> None:
        self.send_booking({(self._window, "sts"): 1 if on else 0},
                          f"Charge schedule {self._window} {'on' if on else 'off'}", on)

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._set(False)


class BookingToLimit(ZeekrControlEntity, SwitchEntity):
    """Row 25 ⏸: start by the schedule, stop at the charge limit (end time ignored)."""

    def __init__(self, coordinator: ZeekrCoordinator) -> None:
        super().__init__(coordinator, "charge_schedule_to_limit", v.booking_to_limit)

    @property
    def is_on(self) -> bool | None:
        return self.shown()

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.send_booking({"priorityToSoc": True}, "Charge schedule: to the limit", True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.send_booking({"priorityToSoc": False}, "Charge schedule: start–end", False)


class ZeekrSwitch(ZeekrControlEntity, SwitchEntity):
    entity_description: ZeekrSwitchDescription

    def __init__(self, coordinator: ZeekrCoordinator,
                 description: ZeekrSwitchDescription) -> None:
        super().__init__(coordinator, description.key, description.state_fn)
        self.entity_description = description

    @property
    def available(self) -> bool:
        fn = self.entity_description.available_fn
        data = self.coordinator.data
        return super().available and (fn is None or (data is not None and fn(data)))

    @property
    def is_on(self) -> bool | None:
        return self.shown()

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.key != "climate" or self.coordinator.data is None:
            return None
        return {"target_temperature": v.climate_target(self.coordinator.data)}

    def _send(self, on: bool) -> None:
        desc = self.entity_description
        if desc.zaf is not None:
            self.send_zaf(desc.zaf(self.coordinator, on), desc.label[0 if on else 1], on)
        elif desc.command is not None:
            self.send(desc.command(self.coordinator, on), on)

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._send(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._send(False)
