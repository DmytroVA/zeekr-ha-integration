"""Buttons — one real command each (spec rows 1, 2, 11, 12, 14, 15, 16)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ZeekrConfigEntry
from . import controls as c
from .commands import Command
from .coordinator import ZeekrCoordinator
from .entity import ZeekrEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class ZeekrButtonDescription(ButtonEntityDescription):
    command: Callable[[], Command] | None = None
    zaf: Callable[[], c.Zones] | None = None
    label: str = ""


BUTTONS: tuple[ZeekrButtonDescription, ...] = (
    ZeekrButtonDescription(key="rapid_warm", zaf=c.rapid_warm, label="Rapid warm-up 15 min"),
    ZeekrButtonDescription(key="rapid_cool", zaf=c.rapid_cool, label="Rapid cool-down 15 min"),
    ZeekrButtonDescription(key="unlock_driver", command=c.unlock_driver),
    ZeekrButtonDescription(key="unlock_trunk", command=c.unlock_trunk),
    ZeekrButtonDescription(key="windows_vent", command=c.windows_vent),
    ZeekrButtonDescription(key="flash", command=c.flash),
    ZeekrButtonDescription(key="horn_flash", command=c.horn_flash),
)


async def async_setup_entry(hass: HomeAssistant, entry: ZeekrConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(
        ZeekrButton(coordinator, description)
        for coordinator in entry.runtime_data.coordinators.values()
        for description in BUTTONS)


class ZeekrButton(ZeekrEntity, ButtonEntity):
    entity_description: ZeekrButtonDescription

    def __init__(self, coordinator: ZeekrCoordinator,
                 description: ZeekrButtonDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    async def async_press(self) -> None:
        desc = self.entity_description
        if desc.zaf is not None:
            self.coordinator.commands.submit_zaf(desc.zaf(), desc.label)
        elif desc.command is not None:
            self.coordinator.commands.submit(desc.command())
