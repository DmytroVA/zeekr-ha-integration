"""Polling coordinator (spec «Опитування», «Обробка помилок і сесій»).

One cycle = status document v2 (always) + qrvs (only with a charge cable or V2L
adapter) + charge/discharge limits (every 15 min or on request) + the car's
charge schedule (every 30 min). 60 s while the car is awake, 5 min while it
sleeps; status reads never wake the car (R7d) and ``latest=true`` is never sent.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import LegacyZeekrClient, jwt_exp
from .api.errors import ZeekrAuthError, ZeekrError, raise_for_code
from .const import (
    AWAKE_MAX_AGE,
    BOOKING_EVERY,
    CLIMATE_TEMP_DEFAULT,
    DURATION_DEFAULT,
    DOMAIN,
    ENDPOINTS,
    FAILS_UNAVAILABLE,
    INTERVAL_ASLEEP,
    INTERVAL_AWAKE,
    LIMITS_EVERY,
    REFRESH_AFTER_COMMAND,
    TOKEN_CHECK_EVERY,
    TOKEN_MIN_TTL,
    UNAVAILABLE_AFTER,
)
from .commands import CommandQueue
from .research import CaptureWriter

_LOGGER = logging.getLogger(__name__)


@dataclass
class ZeekrData:
    """Latest replies (``data`` of each envelope) and when they arrived."""

    status: dict[str, Any] = field(default_factory=dict)
    qrvs: dict[str, Any] | None = None
    soc: dict[str, Any] | None = None
    dsoc: dict[str, Any] | None = None
    booking: dict[str, Any] | None = None
    fetched: dict[str, datetime] = field(default_factory=dict)

    def section(self, name: str) -> dict[str, Any]:
        value = self.status.get(name)
        return value if isinstance(value, dict) else {}

    @property
    def update_time(self) -> datetime | None:
        """``updateTime`` of the status document (car upload time, ms UTC)."""
        raw = self.status.get("updateTime")
        try:
            return dt_util.utc_from_timestamp(int(raw) / 1000)
        except (TypeError, ValueError):
            return None

    @property
    def power_mode(self) -> str | None:
        value = self.section("temStatus").get("powerMode")
        return None if value is None else str(value)

    def is_awake(self, now: datetime) -> bool:
        """«Не спить» = powerMode != "1" and the last upload is fresher than 5 min."""
        upd = self.update_time
        return (self.power_mode != "1" and upd is not None
                and now - upd < AWAKE_MAX_AGE)

    @property
    def cable_or_v2l(self) -> bool:
        ev = self.section("electricVehicleStatus")
        return any(str(ev.get(key, "0")) not in ("0", "")
                   for key in ("statusOfChargerConnection", "disChargeConnectStatus"))


class ZeekrCoordinator(DataUpdateCoordinator[ZeekrData]):
    """Reads one vehicle; keeps the last data through short cloud outages."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: LegacyZeekrClient,
                 vin: str, capture: CaptureWriter, device_name: str = "Zeekr") -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=INTERVAL_AWAKE, always_update=False)
        self.client = client
        self.vin = vin
        self.capture = capture
        self.fail_streak = 0
        self.last_success: datetime | None = None
        self.last_error: str | None = None
        self._next_limits: datetime | None = None
        self._next_booking: datetime | None = None
        self._next_token_check: datetime | None = None
        self.device_name = device_name
        # launch settings of the climate (number/select, stored in HA, never sent alone)
        self.settings: dict[str, Any] = {"temp": CLIMATE_TEMP_DEFAULT, "duration": DURATION_DEFAULT}
        self._unsub_after: list = []
        self.commands = CommandQueue(hass, self)

    # --- public ---------------------------------------------------------------
    def request_limits(self) -> None:
        """Read the charge/discharge limits on the next cycle (after a limit command)."""
        self._next_limits = None

    @callback
    def after_command(self, command: Any) -> None:
        """A command was done: read the status at +25 s and +45 s (upload ≈ 21 s)."""
        params = {p.get("key") for p in (command.params or [])}
        if command.service == "RCS" and "rcs.setting" in params:
            self.request_limits()
        if command.service == "ZAZ" and command.payload and self.data is not None:
            # the car took the whole schedule: show it now, read it back on the next cycle
            self.data.booking = dict(command.payload["bookingDetailSetting"])
            self._next_booking = None
            self.async_update_listeners()

        @callback
        def _refresh(_now: Any) -> None:
            self.hass.async_create_task(self.async_refresh())

        del self._unsub_after[:-8]           # fired timers: unsub is a no-op, keep the list short
        for delay in REFRESH_AFTER_COMMAND:
            self._unsub_after.append(async_call_later(self.hass, delay, _refresh))

    async def async_shutdown_commands(self) -> None:
        for unsub in self._unsub_after:
            unsub()
        self._unsub_after.clear()
        await self.commands.async_stop()

    @property
    def awake(self) -> bool:
        return self.data is not None and self.data.is_awake(dt_util.utcnow())

    # --- cycle ----------------------------------------------------------------
    async def _async_update_data(self) -> ZeekrData:
        now = dt_util.utcnow()
        prev = self.data or ZeekrData()
        try:
            data = await self._read(now, prev)
        except ZeekrAuthError as err:
            await self.capture.async_write({"type": "error", "ep": "auth", "error": str(err)})
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="auth_failed") from err
        except (ZeekrError, TimeoutError) as err:
            return self._failed(now, prev, err)
        if self.fail_streak:
            _LOGGER.info("Zeekr cloud is back after %d failed cycle(s)", self.fail_streak)
        self.fail_streak = 0
        self.last_error = None
        self.last_success = now
        self.update_interval = INTERVAL_AWAKE if data.is_awake(now) else INTERVAL_ASLEEP
        return data

    def _failed(self, now: datetime, prev: ZeekrData, err: Exception) -> ZeekrData:
        """Skip the cycle; ``unavailable`` only after 3+ failures and > 10 min without data."""
        self.fail_streak += 1
        self.last_error = f"{type(err).__name__}: {err}"
        if self.fail_streak == 1:
            _LOGGER.warning("Zeekr cloud request failed (keeping the last data): %s", err)
        else:
            _LOGGER.debug("Zeekr cloud request failed again (%d): %s", self.fail_streak, err)
        stale = self.last_success is None or now - self.last_success > UNAVAILABLE_AFTER
        if self.data is None or (self.fail_streak >= FAILS_UNAVAILABLE and stale):
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="update_failed",
                translation_placeholders={"error": str(err)}) from err
        # Retry at the awake cadence while the cloud is failing.
        self.update_interval = INTERVAL_AWAKE
        return prev

    async def _read(self, now: datetime, prev: ZeekrData) -> ZeekrData:
        await self._check_token(now)
        status = await self._fetch("status")
        data = ZeekrData(status=status or {}, qrvs=prev.qrvs, soc=prev.soc, dsoc=prev.dsoc,
                         booking=prev.booking, fetched=dict(prev.fetched))
        data.fetched["status"] = now
        optional: list[str] = []
        if data.cable_or_v2l:
            optional.append("qrvs")
        else:
            data.qrvs = None
        if self._next_limits is None or now >= self._next_limits:
            optional += ["soc", "dsoc"]
            self._next_limits = now + LIMITS_EVERY
        if self._next_booking is None or now >= self._next_booking:
            optional.append("booking")
            self._next_booking = now + BOOKING_EVERY
        for ep in optional:
            try:
                value = await self._fetch(ep)
            except ZeekrAuthError:
                raise
            except (ZeekrError, TimeoutError) as err:
                _LOGGER.debug("Optional read %s failed: %s", ep, err)
                continue
            setattr(data, ep, value)
            data.fetched[ep] = now
        return data

    async def _check_token(self, now: datetime) -> None:
        if self._next_token_check is not None and now < self._next_token_check:
            return
        if await self.client.ensure_fresh(min_ttl=TOKEN_MIN_TTL):
            await self._note_refresh()
        self._next_token_check = now + TOKEN_CHECK_EVERY

    async def _fetch(self, ep: str) -> Any:
        """One signed read; recorded as a ``sample`` (or ``error``) line."""
        method, path, params = ENDPOINTS[ep]
        before = self.client.account.tokens.access_token
        t0 = time.monotonic()
        try:
            resp = await self.client.tsp_request(method, path, params=params, vin=self.vin)
        except (ZeekrError, TimeoutError) as err:
            await self.capture.async_write(
                {"type": "error", "ep": ep, "error": f"{type(err).__name__}: {err}"})
            raise
        if self.client.account.tokens.access_token != before:   # refreshed on 401
            await self._note_refresh()
        await self.capture.async_write(
            self.capture.sample(ep, int((time.monotonic() - t0) * 1000), resp))
        raise_for_code(str(resp.get("code")), resp.get("msg") or "", path)
        return resp.get("data")

    async def _note_refresh(self) -> None:
        exp = jwt_exp(self.client.account.tokens.access_token)
        _LOGGER.debug("Zeekr access token refreshed")
        await self.capture.async_write(
            {"type": "auth", "event": "refresh", "access_exp": int(exp * 1000) if exp else None})

    def token_expiry(self) -> datetime | None:
        exp = jwt_exp(self.client.account.tokens.access_token)
        return None if exp is None else dt_util.utc_from_timestamp(exp)

    def next_reads(self) -> dict[str, Any]:
        return {"limits": self._next_limits, "booking": self._next_booking,
                "token_check": self._next_token_check,
                "interval_s": self.update_interval.total_seconds()
                if isinstance(self.update_interval, timedelta) else None}
