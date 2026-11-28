"""Constants of the Zeekr Cloud integration (spec: zeekr-cloud docs/integration-spec.md)."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

from .api import const as api_const

DOMAIN: Final = "zeekr_cloud"
MANUFACTURER: Final = "Zeekr"
DEFAULT_NAME: Final = "Zeekr"

# Series code (prefix of vehicle-list appModelCode, e.g. "DC1E-A2") -> model name.
# The app has no such table (VehicleSeries/ModelCodeType hold codes only): DC1E is
# the owner's 001 (verified), BX1E = X (APK ProductCodes: default BX1E wheels
# "ZeekrX"); EF1E/CS1E/CX1E are the public series codes of 009/007/7X. Unknown
# codes fall back to DEFAULT_NAME; the owner can type any name at setup.
MODEL_NAMES: Final[dict[str, str]] = {
    "DC1E": "Zeekr 001",
    "BX1E": "Zeekr X",
    "EF1E": "Zeekr 009",
    "CS1E": "Zeekr 007",
    "CX1E": "Zeekr 7X",
}

# config entry data
CONF_ACCOUNT: Final = "account"      # serialized api.Account (tokens, device, vehicles)
CONF_MOBILE: Final = "mobile"
CONF_REGION: Final = "region_code"
CONF_VIN: Final = "vin"
CONF_VINS: Final = "vins"
CONF_VEHICLES: Final = "vehicles"  # {vin: {"name": …}} — the cars this entry polls
CONF_NAME: Final = "name"          # device name chosen at setup (-> entity_id prefix)
CONF_SMS_CODE: Final = "sms_code"
CONF_TOKENS_JSON: Final = "tokens_json"
DEFAULT_REGION: Final = "+86"

# options
CONF_RESEARCH: Final = "research"
RESEARCH_OFF: Final = "off"
RESEARCH_RECORD: Final = "record"
RESEARCH_RAW: Final = "record_raw"     # + raw services (I6)
RESEARCH_MODES: Final = (RESEARCH_OFF, RESEARCH_RECORD, RESEARCH_RAW)
DEFAULT_RESEARCH: Final = RESEARCH_RECORD

# polling (spec «Опитування»)
INTERVAL_AWAKE: Final = timedelta(seconds=60)
INTERVAL_ASLEEP: Final = timedelta(minutes=5)
AWAKE_MAX_AGE: Final = timedelta(minutes=5)     # older updateTime -> asleep even if powerMode 0
LIMITS_EVERY: Final = timedelta(minutes=15)
BOOKING_EVERY: Final = timedelta(minutes=30)
TOKEN_CHECK_EVERY: Final = timedelta(days=1)
TOKEN_MIN_TTL: Final = 86_400.0                 # refresh when < 1 day left
FAILS_UNAVAILABLE: Final = 3                    # consecutive failed cycles …
UNAVAILABLE_AFTER: Final = timedelta(minutes=10)  # … and this long without data

V1: Final = "/api/v1.0"
# name -> (method, path, params); names = recorder.py endpoint names (same capture format)
ENDPOINTS: Final[dict[str, tuple[str, str, dict | None]]] = {
    "status": ("GET", api_const.PATH_LEGACY_STATUS, {"latest": "false", "target": "new"}),
    "qrvs": ("GET", f"/ms-vehicle-status{V1}/vehicle/status/qrvs", None),
    "soc": ("GET", f"/ms-charge-manage{V1}/charge/getLatestSoc", None),
    "dsoc": ("GET", f"/ms-charge-manage{V1}/charge/getLatestDischargeSoc", None),
    "booking": ("GET", "/ms-charge-manage/api/v2.0/charge/getBookingCharge", None),
}

# research recording (spec «Режим дослідження»)
CAPTURES_DIR: Final = "zeekr_cloud/captures"    # under /config
CAPTURES_KEEP_DAYS: Final = 180

SERVICE_MARK: Final = "mark"
ATTR_TEXT: Final = "text"
