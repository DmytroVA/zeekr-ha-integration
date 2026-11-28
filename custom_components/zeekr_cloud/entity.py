"""Base entity: one device per VIN, ``unique_id`` = ``<VIN>_<key>`` (spec «Загальне»)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .commands import RESULT_DONE, Command, Param
from .const import DOMAIN, OPTIMISTIC_FOR
from .coordinator import ZeekrCoordinator, ZeekrData


class ZeekrEntity(CoordinatorEntity[ZeekrCoordinator]):
    """Entities stay available while the car sleeps; only a dead cloud makes them unavailable."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ZeekrCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.vin}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, coordinator.vin)})


@dataclass(frozen=True, kw_only=True)
class ZeekrValueDescription(EntityDescription):
    """How a read entity gets its state from the latest data."""

    value_fn: Callable[[ZeekrData], Any]
    attrs_fn: Callable[[ZeekrData], dict[str, Any]] | None = None
    # None from value_fn keeps the previous state (SoC/range 0, window with an open door…)
    keep_last: bool = False
    translation_placeholders: dict[str, str] = field(default_factory=dict)


class ZeekrValueEntity(ZeekrEntity):
    """State computed once per coordinator update (``_value``), optionally kept on ``None``."""

    entity_description: ZeekrValueDescription

    def __init__(self, coordinator: ZeekrCoordinator,
                 description: ZeekrValueDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        if description.translation_key:
            self._attr_translation_key = description.translation_key
        if description.translation_placeholders:
            self._attr_translation_placeholders = description.translation_placeholders
        self._value: Any = None
        self._attrs: dict[str, Any] | None = None
        self._read()

    def _read(self) -> None:
        data = self.coordinator.data
        if data is None:
            return
        value = self.entity_description.value_fn(data)
        if value is not None or not self.entity_description.keep_last:
            self._value = value
        if self.entity_description.attrs_fn is not None:
            self._attrs = self.entity_description.attrs_fn(data)

    @callback
    def _handle_coordinator_update(self) -> None:
        self._read()
        super()._handle_coordinator_update()

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        return self._attrs


class ZeekrControlEntity(ZeekrEntity):
    """Entity that sends commands (spec «Як виконується команда», 4).

    After the car confirmed a command (verdict ``1``) the entity shows the desired state
    until the first upload in which the field changed (≈ 21 s), at most 90 s; after a
    failure it shows the car's state at once. Before the verdict — the car's state.
    """

    def __init__(self, coordinator: ZeekrCoordinator, key: str,
                 car_fn: Callable[[ZeekrData], Any]) -> None:
        super().__init__(coordinator, key)
        self._car_fn = car_fn
        self._desired: Any = None
        self._has_desired = False
        self._before: Any = None
        self._unsub_expire: Callable[[], None] | None = None

    def car_value(self) -> Any:
        data = self.coordinator.data
        return None if data is None else self._car_fn(data)

    def shown(self) -> Any:
        return self._desired if self._has_desired else self.car_value()

    # --- sending --------------------------------------------------------------
    def send(self, command: Command, desired: Any) -> None:
        before = self.car_value()
        self.coordinator.commands.submit(
            command, lambda result: self._on_result(result, desired, before))

    def send_zaf(self, zones: dict[str, list[Param]], label: str, desired: Any) -> None:
        before = self.car_value()
        self.coordinator.commands.submit_zaf(
            zones, label, lambda result: self._on_result(result, desired, before))

    def send_booking(self, changes: dict[Any, Any], label: str, desired: Any) -> None:
        before = self.car_value()
        self.coordinator.commands.submit_booking(
            changes, label, lambda result: self._on_result(result, desired, before))

    @callback
    def _on_result(self, result: str, desired: Any, before: Any) -> None:
        self._clear()
        if result == RESULT_DONE and self.car_value() != desired:
            self._desired, self._before, self._has_desired = desired, before, True
            self._unsub_expire = async_call_later(
                self.hass, OPTIMISTIC_FOR.total_seconds(), self._expire)
        if self.hass is not None and self.entity_id:
            self.async_write_ha_state()

    @callback
    def _expire(self, _now: Any) -> None:
        self._unsub_expire = None
        self._clear()
        self.async_write_ha_state()

    def _clear(self) -> None:
        if self._unsub_expire is not None:
            self._unsub_expire()
            self._unsub_expire = None
        self._has_desired = False
        self._desired = self._before = None

    @callback
    def _handle_coordinator_update(self) -> None:
        if self._has_desired:
            car = self.car_value()
            if car != self._before or car == self._desired:
                self._clear()
        super()._handle_coordinator_update()

    async def async_will_remove_from_hass(self) -> None:
        self._clear()
        await super().async_will_remove_from_hass()
