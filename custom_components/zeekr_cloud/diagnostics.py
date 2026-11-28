"""Diagnostics: last status document, limits, polling and token state — masked."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import ZeekrConfigEntry

TO_REDACT = {
    # account / tokens
    "mobile", "device_id", "jwt_token", "user_id", "access_token", "refresh_token",
    "client_id", "legacy_access_token", "legacy_refresh_token",
    # vehicle identity and position
    "vin", "plate_no", "plateNo", "latitude", "longitude", "altitude",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ZeekrConfigEntry
) -> dict[str, Any]:
    runtime = entry.runtime_data
    coord = runtime.coordinator
    data = coord.data
    expiry = coord.token_expiry()
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "polling": {
            "awake": coord.awake,
            "fail_streak": coord.fail_streak,
            "last_success": coord.last_success.isoformat() if coord.last_success else None,
            "last_error": coord.last_error,
            "next": {k: (v.isoformat() if hasattr(v, "isoformat") else v)
                     for k, v in coord.next_reads().items()},
        },
        "token": {"access_expires": expiry.isoformat() if expiry else None},
        "research": {"recording": runtime.capture.enabled},
        "data": async_redact_data({
            "status": data.status if data else None,
            "qrvs": data.qrvs if data else None,
            "soc": data.soc if data else None,
            "dsoc": data.dsoc if data else None,
            "booking": data.booking if data else None,
            "fetched": {k: v.isoformat() for k, v in data.fetched.items()} if data else None,
        }, TO_REDACT),
    }
