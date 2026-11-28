"""Research recording: recorder.py line format, daily rotation, gzip, 180-day prune."""

from __future__ import annotations

from datetime import datetime, timedelta
import gzip
import json
from pathlib import Path

from homeassistant.util import dt as dt_util

from custom_components.zeekr_cloud.const import CAPTURES_DIR, DOMAIN
from custom_components.zeekr_cloud.research import CaptureWriter

from .conftest import VIN


def _lines(path: Path) -> list[dict]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


async def test_samples_and_marks_in_recorder_format(hass, entry, cloud):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(DOMAIN, "mark", {"text": "V2L увімкнено"}, blocking=True)
    base = Path(hass.config.path(CAPTURES_DIR, VIN))
    path = base / f"{dt_util.now().strftime('%Y%m%d')}.jsonl"
    recs = _lines(path)
    assert recs[0]["type"] == "meta" and recs[0]["vin"] == "…3456" and recs[0]["daily"] is True
    samples = [r for r in recs if r["type"] == "sample"]
    assert [s["ep"] for s in samples] == ["status", "soc", "dsoc", "booking"]
    assert samples[0]["code"] == "000000" and samples[0]["msg"] is None
    assert samples[0]["data"]["temStatus"]["powerMode"] == "0"
    assert isinstance(samples[0]["ms"], int) and isinstance(samples[0]["t"], int)
    assert recs[-1] == {"type": "mark", "t": recs[-1]["t"], "text": "V2L увімкнено", "src": "ha"}
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert _lines(path)[-1]["type"] == "stop"


async def test_rotation_gzip_and_prune(hass, tmp_path):
    w = CaptureWriter(hass, tmp_path, meta={"name": "ha"}, enabled=True, keep_days=180)
    tz = dt_util.get_default_time_zone()
    old = tmp_path / "20250101.jsonl.gz"
    tmp_path.mkdir(exist_ok=True)
    old.write_bytes(gzip.compress(b"{}\n"))
    day1 = datetime(2026, 11, 27, 23, 59, tzinfo=tz)
    day2 = day1 + timedelta(minutes=2)
    await hass.async_add_executor_job(w._write, {"type": "sample", "t": 1}, day1)
    await hass.async_add_executor_job(w._write, {"type": "sample", "t": 2}, day2)
    assert not old.exists()                                   # > 180 days
    assert not (tmp_path / "20261127.jsonl").exists()
    y = _lines(tmp_path / "20261127.jsonl.gz")
    assert [r["type"] for r in y] == ["meta", "sample", "stop"] and y[-1]["reason"] == "rotate"
    assert [r["type"] for r in _lines(tmp_path / "20261128.jsonl")] == ["meta", "sample"]


async def test_disabled_writes_nothing(hass, tmp_path):
    w = CaptureWriter(hass, tmp_path / "c", meta={}, enabled=False)
    await w.async_write({"type": "mark", "text": "x"})
    await w.async_close()
    assert not (tmp_path / "c").exists()
