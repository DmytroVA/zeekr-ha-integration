"""Car location (spec «Рух і стан авто» → ``location``).

The position is taken only while ``posCanBeTrusted`` is ``true``; an untrusted fix
(jamming / spoofing) keeps the last trusted one. Spoofing also happens with ``true`` —
that cannot be detected from the document.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import ZeekrConfigEntry
from .coordinator import ZeekrCoordinator
from .entity import ZeekrEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: ZeekrConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(ZeekrTracker(c) for c in entry.runtime_data.coordinators.values())


def _coord(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class ZeekrTracker(ZeekrEntity, TrackerEntity, RestoreEntity):
    _attr_source_type = SourceType.GPS

    def __init__(self, coordinator: ZeekrCoordinator) -> None:
        super().__init__(coordinator, "location")
        self._lat: float | None = None
        self._lon: float | None = None
        self._trusted: bool | None = None
        self._mars: bool | None = None
        self._read()

    def _read(self) -> None:
        data = self.coordinator.data
        if data is None:
            return
        pos = data.section("basic").get("position")
        if not isinstance(pos, dict):
            return
        self._trusted = str(pos.get("posCanBeTrusted", "")).lower() == "true"
        lat, lon = _coord(pos.get("latitude")), _coord(pos.get("longitude"))
        if self._trusted and lat is not None and lon is not None:
            self._lat, self._lon = lat, lon
            self._mars = str(pos.get("marsCoordinates", "")).lower() == "true"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._lat is None and (last := await self.async_get_last_state()) is not None:
            self._lat = _coord(last.attributes.get("latitude"))
            self._lon = _coord(last.attributes.get("longitude"))

    @callback
    def _handle_coordinator_update(self) -> None:
        self._read()
        super()._handle_coordinator_update()

    @property
    def latitude(self) -> float | None:
        return self._lat

    @property
    def longitude(self) -> float | None:
        return self._lon

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"pos_trusted": self._trusted, "mars_coordinates": self._mars}
