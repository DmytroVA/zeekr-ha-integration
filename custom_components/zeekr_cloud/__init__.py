"""Zeekr Cloud — Home Assistant integration for the Zeekr cloud (legacy login scheme).

Spec: zeekr-cloud ``docs/integration-spec.md``. I1 = skeleton: login, polling,
device, diagnostics, research recording; I2 = read entities. Controls come in I3.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .account import account_from_data, account_to_data, default_name, vehicle
from .api import LegacyZeekrClient
from .const import (
    ATTR_TEXT,
    CAPTURES_DIR,
    CONF_ACCOUNT,
    CONF_NAME,
    CONF_RESEARCH,
    CONF_VEHICLES,
    DEFAULT_NAME,
    DEFAULT_RESEARCH,
    DOMAIN,
    ENDPOINTS,
    INTERVAL_AWAKE,
    MANUFACTURER,
    MODEL_NAMES,
    RESEARCH_OFF,
    SERVICE_MARK,
)
from .coordinator import ZeekrCoordinator
from .research import CaptureWriter

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.DEVICE_TRACKER, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class ZeekrRuntime:
    """One cloud session per account; one coordinator + recording per car."""

    client: LegacyZeekrClient
    coordinators: dict[str, ZeekrCoordinator]

    @property
    def captures(self) -> list[CaptureWriter]:
        return [c.capture for c in self.coordinators.values()]


type ZeekrConfigEntry = ConfigEntry[ZeekrRuntime]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the integration-wide services."""

    async def mark(call: ServiceCall) -> None:
        text = str(call.data[ATTR_TEXT]).strip() or "•"
        writers = [writer for entry in hass.config_entries.async_loaded_entries(DOMAIN)
                   for writer in entry.runtime_data.captures if writer.enabled]
        if not writers:
            raise ServiceValidationError(translation_domain=DOMAIN,
                                         translation_key="recording_off")
        for writer in writers:
            await writer.async_write({"type": "mark", "text": text, "src": "ha"})

    hass.services.async_register(DOMAIN, SERVICE_MARK, mark,
                                 schema=vol.Schema({vol.Required(ATTR_TEXT): cv.string}))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ZeekrConfigEntry) -> bool:
    account = account_from_data(entry.data[CONF_ACCOUNT])

    @callback
    def save_tokens() -> None:
        """Tokens changed (refresh rotates the refresh token) -> persist at once."""
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_ACCOUNT: account_to_data(account)})

    client = LegacyZeekrClient(account, async_get_clientsession(hass), on_update=save_tokens)
    research = entry.options.get(CONF_RESEARCH, DEFAULT_RESEARCH)
    devices = dr.async_get(hass)
    coordinators: dict[str, ZeekrCoordinator] = {}
    for vin, conf in entry.data[CONF_VEHICLES].items():
        capture = CaptureWriter(
            hass, Path(hass.config.path(CAPTURES_DIR, vin)),
            meta={"name": "ha", "endpoints": list(ENDPOINTS), "every": INTERVAL_AWAKE.seconds,
                  "vin": "…" + vin[-4:], "note": f"zeekr_cloud {research}", "daily": True},
            enabled=research != RESEARCH_OFF)
        coordinators[vin] = ZeekrCoordinator(hass, entry, client, vin, capture)
        ref = vehicle(account, vin)
        devices.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, vin)},
            manufacturer=MANUFACTURER,
            model=default_name(ref, MODEL_NAMES, "") or None,
            model_id=ref.model or None,
            sw_version=ref.os_version or None,
            name=conf.get(CONF_NAME) or default_name(ref, MODEL_NAMES, DEFAULT_NAME),
            serial_number=vin,
        )

    # Cars removed in the options: drop their devices from this entry.
    for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
        if not any(dom == DOMAIN and ident in coordinators for dom, ident in device.identifiers):
            devices.async_update_device(device.id, remove_config_entry_id=entry.entry_id)

    # Cars one after another: a 401 on the first refreshes the shared token once.
    for coordinator in coordinators.values():
        await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = ZeekrRuntime(client, coordinators)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ZeekrConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        for writer in entry.runtime_data.captures:
            await writer.async_close()
    return unloaded
