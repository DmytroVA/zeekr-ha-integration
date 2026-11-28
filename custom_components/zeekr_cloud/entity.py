"""Base entity: one device per VIN, ``unique_id`` = ``<VIN>_<key>`` (spec «Загальне»)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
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
