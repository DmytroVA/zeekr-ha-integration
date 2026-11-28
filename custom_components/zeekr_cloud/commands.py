"""Remote commands (spec «Керування» → «Як виконується команда», «Сценарії»).

Every request here is a real command that physically acts on the car.

- One command at a time per car: while the car runs one, it rejects another (R7g),
  so jobs wait in a queue; the next one starts after the verdict of the previous.
- ``ZAF`` zones (climate, seats, wheel, defrost) arriving within 1.5 s are merged into
  one ``ZAF`` request: one command, one verdict, shared by every caller.
- ``POST`` → ``sessionId``; ``queryProcessResult`` every 2 s up to 60 s (windows 45 s):
  ``1`` = done, ``2`` = rejected by the car (no reason given), nothing = no answer.
- Callers do not wait (a script returns at once); the result goes to the log, the
  logbook, the ``zeekr_cloud_command`` event and the research recording.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from homeassistant.components.logbook import async_log_entry
from homeassistant.core import HomeAssistant, callback

from .api.errors import ZeekrAuthError, ZeekrError
from .const import (
    COMMAND_POLL_EVERY,
    COMMAND_TIMEOUT,
    COMMAND_TIMEOUT_WINDOWS,
    DOMAIN,
    EVENT_COMMAND,
    PATH_BOOKING_SET,
    PATH_CHARGE_CONTROL,
    PATH_CONTROL,
    PATH_CONTROL_RESULT,
    ZAF_BATCH_WINDOW,
)

_LOGGER = logging.getLogger(__name__)

OK = "000000"
RESULT_DONE = "done"
RESULT_REJECTED = "rejected"
RESULT_NO_ANSWER = "no_answer"
RESULT_ERROR = "error"

type Param = dict[str, Any]


def kv(key: str, value: Any) -> Param:
    return {"key": key, "value": value}


@dataclass
class Command:
    """One request of the app's ``RemoteControlReq`` shape."""

    service: str                          # serviceId: ZAF, RDU, RWS, RCS…
    command: str | None                   # "start" / "stop" / "" (ZAF, RHL)
    params: list[Param] | None            # None -> no ``setting`` at all (ZAN)
    label: str                            # what physically happens (for the logbook)
    path: str = PATH_CONTROL
    payload: dict[str, Any] | None = None  # a body of another shape (ZAZ)

    def body(self) -> dict[str, Any]:
        if self.payload is not None:
            return self.payload
        body: dict[str, Any] = {"serviceId": self.service}
        if self.command is not None:
            body["command"] = self.command
        if self.params is not None:
            body["setting"] = {"serviceParameters": self.params}
        return body


def rc(service: str, command: str | None, params: list[Param] | None, label: str) -> Command:
    return Command(service, command, params, label)


def rcs(command: str, params: list[Param], label: str) -> Command:
    return Command("RCS", command, params, label, path=PATH_CHARGE_CONTROL)


def zone_of(key: str) -> str:
    """``SH.11.level`` -> ``SH.11``; ``AC.temp`` -> ``AC`` (one zone = one feature)."""
    parts = key.split(".")
    return ".".join(parts[:2]) if parts[0] in ("SH", "SV") else parts[0]


def zaf(zones: dict[str, list[Param]], label: str) -> Command:
    """ZAF request from zone -> params (``command: ""`` as the app, R7f)."""
    return rc("ZAF", "", [p for params in zones.values() for p in params], label)


def zaf_zone(key: str, on: bool, level: str | None = None,
             duration: int | None = None) -> dict[str, list[Param]]:
    """One ZAF zone as ZAFReqParams builds it: off = only ``<key>=false``."""
    if not on:
        return {key: [kv(key, False)]}
    params = [kv(key, True)]
    if level is not None:
        params.append(kv(f"{key}.level", level))
    if duration is not None:
        params.append(kv(f"{key}.duration", duration))
    return {key: params}


@dataclass
class Job:
    command: Command | None                 # None for a ZAF / ZAZ batch until it is closed
    zones: dict[str, list[Param]] = field(default_factory=dict)
    booking: dict[str, Any] | None = None   # ZAZ changes: {"priorityToSoc": b, (id, field): v}
    labels: list[str] = field(default_factory=list)
    ready_at: float = 0.0                   # monotonic; a ZAF batch waits for more zones
    open: bool = True
    done: asyncio.Future[str] | None = None
    callbacks: list[Callable[[str], None]] = field(default_factory=list)

    def build(self, current_booking: dict[str, Any] | None = None) -> Command:
        if self.command is not None:
            return self.command
        if self.booking is not None:
            return booking_command(current_booking, self.booking, "; ".join(self.labels))
        return zaf(self.zones, "; ".join(self.labels))


def booking_settings(current: dict[str, Any] | None,
                     changes: dict[Any, Any]) -> dict[str, Any]:
    """The whole car schedule (ZAZ writes it in one request) = last read + changes."""
    current = current or {}
    settings = []
    for row in current.get("settings") or []:
        if not isinstance(row, dict) or row.get("id") is None:
            continue
        item = {"id": int(row["id"]), "sts": int(row.get("sts") or 0),
                "startTime": str(row.get("startTime") or "00:00:00"),
                "endTime": str(row.get("endTime") or "00:00:00")}
        for fld in ("sts", "startTime", "endTime"):
            if (item["id"], fld) in changes:
                item[fld] = changes[(item["id"], fld)]
        settings.append(item)
    prio = changes.get("priorityToSoc", current.get("priorityToSoc"))
    return {"priorityToSoc": bool(prio) and str(prio).lower() not in ("false", "0"),
            "settings": settings}


def booking_command(current: dict[str, Any] | None, changes: dict[Any, Any],
                    label: str) -> Command:
    """``setBookingCharge`` as BookingChargeRequestBean: {serviceId ZAZ, bookingDetailSetting}."""
    return Command("ZAZ", None, None, label, path=PATH_BOOKING_SET,
                   payload={"serviceId": "ZAZ",
                            "bookingDetailSetting": booking_settings(current, changes)})


class CommandQueue:
    """Per-car serial queue; one worker task, started on demand."""

    def __init__(self, hass: HomeAssistant, coordinator: Any) -> None:
        self.hass = hass
        self.coordinator = coordinator
        self._jobs: list[Job] = []
        self._worker: asyncio.Task | None = None
        self.running: str | None = None       # label of the command in flight
        self.last: dict[str, Any] | None = None

    # --- public ---------------------------------------------------------------
    @callback
    def submit(self, command: Command,
               on_result: Callable[[str], None] | None = None) -> None:
        """Queue a non-ZAF command; returns at once."""
        job = Job(command=command, labels=[command.label])
        if on_result:
            job.callbacks.append(on_result)
        self._push(job)

    @callback
    def submit_zaf(self, zones: dict[str, list[Param]], label: str,
                   on_result: Callable[[str], None] | None = None) -> None:
        """Add ZAF zones to the open batch (or open one for 1.5 s); returns at once."""
        job = next((j for j in self._jobs
                    if j.command is None and j.booking is None and j.open), None)
        if job is None:
            job = Job(command=None, ready_at=time.monotonic() + ZAF_BATCH_WINDOW)
            self._push(job)
        job.zones.update(zones)              # a later change of the same zone wins
        job.labels.append(label)
        if on_result:
            job.callbacks.append(on_result)

    @callback
    def submit_booking(self, changes: dict[Any, Any], label: str,
                       on_result: Callable[[str], None] | None = None) -> None:
        """Change the car's charge schedule; changes within 1.5 s go out as one ZAZ."""
        job = next((j for j in self._jobs if j.booking is not None and j.open), None)
        if job is None:
            job = Job(command=None, booking={},
                      ready_at=time.monotonic() + ZAF_BATCH_WINDOW)
            self._push(job)
        job.booking.update(changes)
        job.labels.append(label)
        if on_result:
            job.callbacks.append(on_result)

    @property
    def pending(self) -> int:
        return len(self._jobs)

    async def async_stop(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            try:
                await self._worker
            except asyncio.CancelledError:
                pass
            self._worker = None
        self._jobs.clear()

    # --- worker ---------------------------------------------------------------
    def _push(self, job: Job) -> None:
        self._jobs.append(job)
        if self._worker is None or self._worker.done():
            self._worker = self.hass.async_create_background_task(
                self._run(), f"{DOMAIN} commands {self.coordinator.vin[-4:]}")

    async def _run(self) -> None:
        while self._jobs:
            job = self._jobs[0]
            delay = job.ready_at - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            job.open = False
            self._jobs.pop(0)
            data = self.coordinator.data
            command = job.build(data.booking if data is not None else None)
            self.running = command.label
            try:
                result = await self._execute(command)
            except Exception:                 # never let the worker die silently
                _LOGGER.exception("Zeekr command %s failed", command.service)
                result = RESULT_ERROR
            finally:
                self.running = None
            for cb in job.callbacks:
                try:
                    cb(result)
                except Exception:
                    _LOGGER.exception("Zeekr command callback failed")

    async def _execute(self, command: Command) -> str:
        coord = self.coordinator
        body = command.body()
        t0 = time.monotonic()
        detail: str | None = None
        resp: dict[str, Any] | None = None
        verdict: dict[str, Any] | None = None
        try:
            resp = await coord.client.tsp_request("POST", command.path, payload=body,
                                                  vin=coord.vin)
            code = str(resp.get("code"))
            data = resp.get("data")
            sid = data.get("sessionId") if isinstance(data, dict) else None
            if code != OK or not sid:
                result, detail = RESULT_ERROR, f"{code} {resp.get('msg') or ''}".strip()
            else:
                result, verdict = await self._wait_verdict(command, str(sid), t0)
        except ZeekrAuthError as err:
            result, detail = RESULT_ERROR, str(err)
            coord.config_entry.async_start_reauth(self.hass)
        except (ZeekrError, TimeoutError) as err:
            result, detail = RESULT_ERROR, f"{type(err).__name__}: {err}"
        elapsed = round(time.monotonic() - t0, 1)
        self.last = {"service": command.service, "command": command.command,
                     "label": command.label, "result": result, "detail": detail,
                     "seconds": elapsed}
        await coord.capture.async_write({
            "type": "command", "src": "ha", "path": command.path, "body": body,
            "resp": resp, "verdict": verdict, "result": result, "after_s": elapsed})
        self._report(command, result, detail, elapsed)
        if result == RESULT_DONE:
            coord.after_command(command)
        return result

    async def _wait_verdict(self, command: Command, sid: str,
                            t0: float) -> tuple[str, dict[str, Any] | None]:
        coord = self.coordinator
        limit = COMMAND_TIMEOUT_WINDOWS if command.service == "RWS" else COMMAND_TIMEOUT
        data: dict[str, Any] | None = None
        while time.monotonic() - t0 < limit:
            await asyncio.sleep(COMMAND_POLL_EVERY)
            try:
                resp = await coord.client.tsp_request(
                    "GET", PATH_CONTROL_RESULT, params={"sessionId": sid}, vin=coord.vin)
            except (ZeekrError, TimeoutError) as err:
                _LOGGER.debug("queryProcessResult failed: %s", err)
                continue
            data = resp.get("data") if isinstance(resp.get("data"), dict) else None
            status = str((data or {}).get("status"))
            if status == "1":
                return RESULT_DONE, data
            if status == "2":
                return RESULT_REJECTED, data
        return RESULT_NO_ANSWER, data

    def _report(self, command: Command, result: str, detail: str | None,
                elapsed: float) -> None:
        coord = self.coordinator
        text = {RESULT_DONE: "done", RESULT_REJECTED: "rejected by the car",
                RESULT_NO_ANSWER: "no answer from the car", RESULT_ERROR: "failed"}[result]
        message = f"{command.label}: {text} ({elapsed} s)" + (f" — {detail}" if detail else "")
        if result == RESULT_DONE:
            _LOGGER.debug("Zeekr command %s", message)
        else:
            _LOGGER.warning("Zeekr command %s", message)
        async_log_entry(self.hass, coord.device_name, message, DOMAIN)
        self.hass.bus.async_fire(EVENT_COMMAND, {
            "vin": coord.vin, "service": command.service, "command": command.command,
            "label": command.label, "result": result, "detail": detail, "seconds": elapsed})
