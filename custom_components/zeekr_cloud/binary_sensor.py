"""Binary sensors (spec «Сутності — читання»)."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import ZeekrConfigEntry
from . import values as v
from .entity import ZeekrValueDescription, ZeekrValueEntity
from .values import EV, RUNNING, SAFETY

PARALLEL_UPDATES = 0

Cls = BinarySensorDeviceClass


@dataclass(frozen=True, kw_only=True)
class ZeekrBinaryDescription(ZeekrValueDescription, BinarySensorEntityDescription):
    """Binary sensor of the status document."""


def _doors() -> list[ZeekrBinaryDescription]:
    out: list[ZeekrBinaryDescription] = []
    for pos, suffix in v.POSITIONS.items():
        out.append(ZeekrBinaryDescription(
            key=f"door_{pos}", device_class=Cls.DOOR,
            value_fn=lambda d, s=suffix: v.eq(d, SAFETY, f"doorOpenStatus{s}", 1)))
        out.append(ZeekrBinaryDescription(   # lock class: on = unlocked
            key=f"door_lock_{pos}", device_class=Cls.LOCK, entity_registry_enabled_default=False,
            value_fn=lambda d, s=suffix: v.eq(d, SAFETY, f"doorLockStatus{s}", 0)))
    return out


BINARY_SENSORS: tuple[ZeekrBinaryDescription, ...] = (
    # charging
    ZeekrBinaryDescription(
        key="plugged_in", device_class=Cls.PLUG,
        value_fn=lambda d: v.plugged_in(d) if d.status else None),
    ZeekrBinaryDescription(
        key="charging", device_class=Cls.BATTERY_CHARGING,
        value_fn=lambda d: v.charging(d) if d.status else None),
    ZeekrBinaryDescription(
        key="charge_lid", device_class=Cls.OPENING,
        value_fn=lambda d: v.eq(d, EV, "chargeLidDcAcStatus", 1)),
    ZeekrBinaryDescription(
        key="charge_scheduled", value_fn=v.charge_scheduled, attrs_fn=v.booking_attrs,
        entity_registry_enabled_default=False),     # not verified live (codes.md, open 6)
    # V2L
    ZeekrBinaryDescription(
        key="v2l_active", device_class=Cls.POWER,
        value_fn=lambda d: v.v2l_active(d) if d.status else None),
    # body
    *_doors(),
    ZeekrBinaryDescription(
        key="trunk", device_class=Cls.OPENING,
        value_fn=lambda d: v.eq(d, SAFETY, "trunkOpenStatus", 1)),
    ZeekrBinaryDescription(
        key="trunk_lock", device_class=Cls.LOCK,
        value_fn=lambda d: v.eq(d, SAFETY, "trunkLockStatus", 0)),
    ZeekrBinaryDescription(
        key="hood", device_class=Cls.OPENING,
        value_fn=lambda d: v.eq(d, SAFETY, "engineHoodOpenStatus", 1, 3)),
    ZeekrBinaryDescription(
        key="windows", device_class=Cls.WINDOW, value_fn=v.windows_open, keep_last=True),
    ZeekrBinaryDescription(
        key="parking_brake", entity_registry_enabled_default=False,
        value_fn=lambda d: v.eq(d, SAFETY, "electricParkBrakeStatus", 1)),
    ZeekrBinaryDescription(
        key="low_beam", device_class=Cls.LIGHT, entity_registry_enabled_default=False,
        value_fn=lambda d: v.eq(d, RUNNING, "loBeam", 1)),
    ZeekrBinaryDescription(
        key="high_beam", device_class=Cls.LIGHT, entity_registry_enabled_default=False,
        value_fn=lambda d: v.eq(d, RUNNING, "hiBeam", 1)),
    # car state
    ZeekrBinaryDescription(
        key="awake", value_fn=lambda d: d.is_awake(dt_util.utcnow()) if d.status else None,
        attrs_fn=lambda d: {"power_mode": d.power_mode}),
    # maintenance
    ZeekrBinaryDescription(
        key="tyre_warning", device_class=Cls.PROBLEM,
        value_fn=v.tyre_warning, attrs_fn=v.tyre_warnings),
)


async def async_setup_entry(hass: HomeAssistant, entry: ZeekrConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(
        ZeekrBinarySensor(coordinator, description)
        for coordinator in entry.runtime_data.coordinators.values()
        for description in BINARY_SENSORS)


class ZeekrBinarySensor(ZeekrValueEntity, BinarySensorEntity):
    entity_description: ZeekrBinaryDescription

    @property
    def is_on(self) -> bool | None:
        return self._value
