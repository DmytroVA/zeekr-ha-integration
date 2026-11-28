"""Zeekr Cloud — Home Assistant integration for the Zeekr cloud (legacy login scheme).

Spec: zeekr-cloud ``docs/integration-spec.md``. I1 = skeleton: login, polling,
device, diagnostics, research recording; I2 = read entities; I3 = controls 1–22
with a command queue per car and ZAF merging, services ``refresh`` / ``climate_start``.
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
    CLIMATE_TEMP_MAX,
    CLIMATE_TEMP_MIN,
    DURATIONS,
    DEFAULT_NAME,
    DEFAULT_RESEARCH,
    DOMAIN,
    ENDPOINTS,
    INTERVAL_AWAKE,
    MANUFACTURER,
    MODEL_NAMES,
    RESEARCH_OFF,
    SERVICE_CLIMATE_START,
    SERVICE_MARK,
    SERVICE_REFRESH,
)
from . import controls
from .coordinator import ZeekrCoordinator
from .values import SEATS
from .research import CaptureWriter

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR, Platform.BUTTON, Platform.COVER, Platform.DEVICE_TRACKER,
    Platform.LOCK, Platform.NUMBER, Platform.SELECT, Platform.SENSOR, Platform.SWITCH, Platform.TIME,
]

ATTR_DEVICE_ID = "device_id"
ATTR_TEMPERATURE = "temperature"
ATTR_DURATION = "duration"
ATTR_SEAT_HEAT = {seat: f"seat_heat_{seat}" for seat in SEATS}
ATTR_SEAT_VENT = {seat: f"seat_vent_{seat}" for seat, (_p, _h, vent) in SEATS.items() if vent}
ATTR_WHEEL = "steering_wheel_heat"
ATTR_DEFROST = "defrost"

LEVEL = vol.All(vol.Coerce(int), vol.Range(min=0, max=3))
REFRESH_SCHEMA = vol.Schema({vol.Optional(ATTR_DEVICE_ID): vol.All(cv.ensure_list, [cv.string])})
CLIMATE_SCHEMA = vol.Schema({
    vol.Optional(ATTR_DEVICE_ID): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional(ATTR_TEMPERATURE): vol.All(
        vol.Coerce(float), vol.Range(min=CLIMATE_TEMP_MIN, max=CLIMATE_TEMP_MAX)),
    vol.Optional(ATTR_DURATION): vol.All(vol.Coerce(int), vol.In(DURATIONS)),
    **{vol.Optional(key): LEVEL for key in (*ATTR_SEAT_HEAT.values(), *ATTR_SEAT_VENT.values())},
    vol.Optional(ATTR_WHEEL): cv.boolean,
    vol.Optional(ATTR_DEFROST): cv.boolean,
})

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

    async def refresh(call: ServiceCall) -> None:
        """Read the status now (``latest=false`` as always — does not wake the car)."""
        for coordinator in _targets(hass, call, allow_all=True):
            await coordinator.async_request_refresh()

    async def climate_start(call: ServiceCall) -> None:
        """Climate + seats + wheel + defrost in ONE ZAF; parameters from the call only."""
        for coordinator in _targets(hass, call, allow_all=False):
            duration = call.data.get(ATTR_DURATION, coordinator.settings["duration"])
            temp = call.data.get(ATTR_TEMPERATURE, coordinator.settings["temp"])
            zones = controls.climate(True, temp, duration)
            parts = [f"climate {temp:.1f} °C {duration} min"]
            for seat, (pos, _heat, _vent) in SEATS.items():
                for attrs, build, what in ((ATTR_SEAT_HEAT, controls.seat_heat, "heat"),
                                           (ATTR_SEAT_VENT, controls.seat_vent, "vent")):
                    level = call.data.get(attrs.get(seat, ""), 0)
                    if level:
                        zones.update(build(pos, str(level), duration))
                        parts.append(f"seat {what} {seat} {level}")
            if call.data.get(ATTR_WHEEL):
                zones.update(controls.wheel_heat(True, duration))
                parts.append("wheel")
            if call.data.get(ATTR_DEFROST):
                zones.update(controls.defrost(True))
                parts.append("defrost")
            coordinator.commands.submit_zaf(zones, "Climate start: " + ", ".join(parts))

    hass.services.async_register(DOMAIN, SERVICE_REFRESH, refresh, schema=REFRESH_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_CLIMATE_START, climate_start,
                                 schema=CLIMATE_SCHEMA)
    return True


def _targets(hass: HomeAssistant, call: ServiceCall, allow_all: bool) -> list[ZeekrCoordinator]:
    """Cars by ``device_id``; without it — all cars (``refresh``) or the only car."""
    cars = {vin: coord for entry in hass.config_entries.async_loaded_entries(DOMAIN)
            for vin, coord in entry.runtime_data.coordinators.items()}
    ids = call.data.get(ATTR_DEVICE_ID)
    if not ids:
        if not cars or (not allow_all and len(cars) > 1):
            raise ServiceValidationError(translation_domain=DOMAIN,
                                         translation_key="choose_vehicle")
        return list(cars.values())
    devices = dr.async_get(hass)
    out: list[ZeekrCoordinator] = []
    for device_id in ids:
        device = devices.async_get(device_id)
        vin = next((ident for dom, ident in device.identifiers if dom == DOMAIN), None) \
            if device else None
        if vin not in cars:
            raise ServiceValidationError(translation_domain=DOMAIN,
                                         translation_key="unknown_vehicle")
        out.append(cars[vin])
    return out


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
        ref = vehicle(account, vin)
        name = conf.get(CONF_NAME) or default_name(ref, MODEL_NAMES, DEFAULT_NAME)
        coordinators[vin] = ZeekrCoordinator(hass, entry, client, vin, capture, name)
        devices.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, vin)},
            manufacturer=MANUFACTURER,
            model=default_name(ref, MODEL_NAMES, "") or None,
            model_id=ref.model or None,
            sw_version=ref.os_version or None,
            name=name,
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
    runtime: ZeekrRuntime | None = getattr(entry, "runtime_data", None)
    if unloaded and runtime is not None:
        for coordinator in runtime.coordinators.values():
            await coordinator.async_shutdown_commands()
        for writer in runtime.captures:
            await writer.async_close()
    return unloaded
