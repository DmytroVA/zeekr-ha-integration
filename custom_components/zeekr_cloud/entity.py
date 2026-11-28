"""Base entity: one device per VIN, ``unique_id`` = ``<VIN>_<key>`` (spec «Загальне»)."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ZeekrCoordinator


class ZeekrEntity(CoordinatorEntity[ZeekrCoordinator]):
    """Entities stay available while the car sleeps; only a dead cloud makes them unavailable."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ZeekrCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.vin}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, coordinator.vin)})
