"""Windows (row 13): all four together — open fully / close.

``RWS … pos=<%>`` exists in the app model but no screen sends it; whether the car takes
it is not known (R7g), so no ``set_position`` until it is verified.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.cover import CoverDeviceClass, CoverEntity, CoverEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ZeekrConfigEntry
from . import controls as c
from . import values as v
from .coordinator import ZeekrCoordinator
from .entity import ZeekrControlEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: ZeekrConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(ZeekrWindows(c) for c in entry.runtime_data.coordinators.values())


class ZeekrWindows(ZeekrControlEntity, CoverEntity):
    _attr_device_class = CoverDeviceClass.WINDOW
    _attr_supported_features = CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE

    def __init__(self, coordinator: ZeekrCoordinator) -> None:
        super().__init__(coordinator, "windows", v.windows_closed)

    @property
    def is_closed(self) -> bool | None:
        return self.shown()

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        data = self.coordinator.data
        if data is None:
            return None
        return {f"position_{p}": v.window(data, p) for p in v.POSITIONS}

    async def async_open_cover(self, **kwargs: Any) -> None:
        self.send(c.windows_open(), False)

    async def async_close_cover(self, **kwargs: Any) -> None:
        self.send(c.windows_close(), True)
