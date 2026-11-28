"""Lock (row 10): ``RDU start door=all`` unlocks all doors and the trunk; ``RDL stop`` locks."""

from __future__ import annotations

from typing import Any

from homeassistant.components.lock import LockEntity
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
    async_add_entities(ZeekrLock(c) for c in entry.runtime_data.coordinators.values())


class ZeekrLock(ZeekrControlEntity, LockEntity):
    def __init__(self, coordinator: ZeekrCoordinator) -> None:
        super().__init__(coordinator, "locks", v.locked)

    @property
    def is_locked(self) -> bool | None:
        return self.shown()

    async def async_lock(self, **kwargs: Any) -> None:
        self.send(c.lock_all(), True)

    async def async_unlock(self, **kwargs: Any) -> None:
        self.send(c.unlock_all(), False)
