"""Zeekr Cloud — Home Assistant integration for the Zeekr cloud (legacy login scheme).

Spec: zeekr-cloud ``docs/integration-spec.md``. I1 = skeleton: login, polling,
device, diagnostics, research recording. Entities come in I2, controls in I3.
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

from .account import account_from_data, account_to_data, vehicle
from .api import LegacyZeekrClient
from .const import (
    ATTR_TEXT,
    CAPTURES_DIR,
    CONF_ACCOUNT,
    CONF_NAME,
    CONF_RESEARCH,
    CONF_VIN,
    DEFAULT_NAME,
    DEFAULT_RESEARCH,
    DOMAIN,
    ENDPOINTS,
    INTERVAL_AWAKE,
    MANUFACTURER,
    RESEARCH_OFF,
    SERVICE_MARK,
)
from .coordinator import ZeekrCoordinator
from .research import CaptureWriter

PLATFORMS: list[Platform] = []     # I2: sensor, binary_sensor, device_tracker; I3: controls

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class ZeekrRuntime:
    client: LegacyZeekrClient
    coordinator: ZeekrCoordinator
    capture: CaptureWriter


type ZeekrConfigEntry = ConfigEntry[ZeekrRuntime]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the integration-wide services."""

    async def mark(call: ServiceCall) -> None:
        text = str(call.data[ATTR_TEXT]).strip() or "•"
        writers = [entry.runtime_data.capture
                   for entry in hass.config_entries.async_loaded_entries(DOMAIN)
                   if entry.runtime_data.capture.enabled]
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
    vin = entry.data[CONF_VIN]

    @callback
    def save_tokens() -> None:
        """Tokens changed (refresh rotates the refresh token) -> persist at once."""
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_ACCOUNT: account_to_data(account)})

    client = LegacyZeekrClient(account, async_get_clientsession(hass), on_update=save_tokens)
    research = entry.options.get(CONF_RESEARCH, DEFAULT_RESEARCH)
    capture = CaptureWriter(
        hass, Path(hass.config.path(CAPTURES_DIR)),
        meta={"name": "ha", "endpoints": list(ENDPOINTS), "every": INTERVAL_AWAKE.seconds,
              "vin": "…" + vin[-4:], "note": f"zeekr_cloud {research}", "daily": True},
        enabled=research != RESEARCH_OFF)
    coordinator = ZeekrCoordinator(hass, entry, client, vin, capture)

    ref = vehicle(account, vin)
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, vin)},
        manufacturer=MANUFACTURER,
        model=ref.model or None,
        sw_version=ref.os_version or None,
        name=entry.data.get(CONF_NAME) or DEFAULT_NAME,
        serial_number=vin,
    )

    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = ZeekrRuntime(client, coordinator, capture)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ZeekrConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.capture.async_close()
    return unloaded
