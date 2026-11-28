"""Diagnostics never leak tokens, phone, VIN, plate or coordinates."""

from __future__ import annotations

import json

from custom_components.zeekr_cloud.diagnostics import async_get_config_entry_diagnostics

from .conftest import VIN


async def test_diagnostics_masked(hass, entry, cloud):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    diag = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(diag, ensure_ascii=False)
    for secret in (VIN, VIN[-6:], "13800000000", "RT1", "JWT", "A12345", "30.1", "120.2", "DEV1"):
        assert secret not in text, secret
    car = diag["vehicles"][0]
    assert car["vin"] == "…3456" and car["data"]["status"]["temStatus"]["powerMode"] == "0"
    assert car["polling"]["awake"] is True and diag["token"]["access_expires"]
