"""Research recording: every cloud reply -> /config/zeekr_cloud/captures/YYYYMMDD.jsonl.

Same line format as ``tools/recorder.py --daily`` in zeekr-cloud, so its
``analyze.py`` / ``live_timeline.py`` read these files unchanged:

    {"type":"meta",  "t":…, "name":"ha", "endpoints":[…], "every":60, "vin":"…1234", …}
    {"type":"sample","t":…, "ep":"status", "ms":412, "code":"000000", "msg":null, "data":{…}}
    {"type":"mark",  "t":…, "text":"…", "src":"ha"}
    {"type":"error", "t":…, "ep":"status", "error":"…"}
    {"type":"auth",  "t":…, "event":"refresh", "access_exp":…}
    {"type":"stop",  "t":…, "reason":"rotate|unload"}

A new file starts at local midnight (HA time zone); finished days are gzipped,
files older than 180 days are deleted. Raw data has the VIN and coordinates —
it stays on the HA host.
"""

from __future__ import annotations

import gzip
import json
import logging
import shutil
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CAPTURES_KEEP_DAYS

_LOGGER = logging.getLogger(__name__)


def now_ms() -> int:
    return int(time.time() * 1000)


class CaptureWriter:
    """Append-only daily JSONL writer; all file I/O runs in the executor."""

    def __init__(self, hass: HomeAssistant, base: Path, meta: dict[str, Any],
                 enabled: bool, keep_days: int = CAPTURES_KEEP_DAYS) -> None:
        self.hass = hass
        self.base = base
        self.meta = meta
        self.enabled = enabled
        self.keep_days = keep_days
        self._path: Path | None = None
        self._lock = threading.Lock()
        self._warned = False

    # --- async API ----------------------------------------------------------
    async def async_write(self, rec: dict[str, Any]) -> None:
        if not self.enabled:
            return
        rec.setdefault("t", now_ms())
        await self.hass.async_add_executor_job(self._write, rec, dt_util.now())

    async def async_close(self, reason: str = "unload") -> None:
        if self.enabled and self._path is not None:
            await self.async_write({"type": "stop", "reason": reason})

    def sample(self, ep: str, ms: int, resp: dict | None) -> dict[str, Any]:
        code = str((resp or {}).get("code"))
        return {"type": "sample", "t": now_ms(), "ep": ep, "ms": ms, "code": code,
                "msg": (resp or {}).get("msg") if code != "000000" else None,
                "data": (resp or {}).get("data")}

    # --- executor -----------------------------------------------------------
    def path_for(self, now: datetime) -> Path:
        return self.base / f"{now.strftime('%Y%m%d')}.jsonl"

    def _write(self, rec: dict[str, Any], now: datetime) -> None:
        with self._lock:
            try:
                path = self.path_for(now)
                if path != self._path:
                    self._open(path, now)
                _append(path, rec)
            except OSError as exc:
                if not self._warned:
                    _LOGGER.warning("Research recording to %s failed: %s", self.base, exc)
                    self._warned = True
                return
            self._warned = False

    def _open(self, path: Path, now: datetime) -> None:
        self.base.mkdir(parents=True, exist_ok=True)
        if self._path is not None and self._path.exists():
            _append(self._path, {"type": "stop", "t": now_ms(), "reason": "rotate"})
        self._path = path
        _append(path, {**self.meta, "type": "meta", "t": now_ms()})
        for old in self.base.glob("*.jsonl"):     # yesterday, or days left by a restart
            if old != path:
                gzip_file(old)
        self.prune(now)

    def prune(self, now: datetime) -> None:
        cutoff = (now - timedelta(days=self.keep_days)).strftime("%Y%m%d")
        for old in self.base.glob("*.jsonl*"):
            day = old.name.split(".", 1)[0]
            if len(day) == 8 and day.isdigit() and day < cutoff:
                old.unlink(missing_ok=True)


def _append(path: Path, rec: dict[str, Any]) -> None:
    line = json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(line)


def gzip_file(path: Path) -> None:
    """path -> path.gz (appends if a .gz of that day already exists)."""
    with open(path, "rb") as src, gzip.open(f"{path}.gz", "ab") as dst:
        shutil.copyfileobj(src, dst)
    path.unlink()
