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

# commands (spec «Керування» → «Як виконується команда»)
PATH_CONTROL: Final = api_const.PATH_LEGACY_CONTROL          # remoteControl/control
PATH_CONTROL_RESULT: Final = "/ms-remote-control/v1.0/remoteControl/queryProcessResult"
PATH_CHARGE_CONTROL: Final = f"/ms-charge-manage{V1}/charge/control"   # RCS
PATH_BOOKING_SET: Final = "/ms-charge-manage/api/v2.0/charge/setBookingCharge"   # ZAZ
COMMAND_POLL_EVERY: Final = 2.0           # s between queryProcessResult reads
COMMAND_TIMEOUT: Final = 60.0             # s without a verdict -> "no answer"
COMMAND_TIMEOUT_WINDOWS: Final = 45.0
ZAF_BATCH_WINDOW: Final = 1.5             # s: ZAF zones arriving together -> one ZAF
REFRESH_AFTER_COMMAND: Final = (25, 45)   # s: extra status reads (upload ≈ 21 s)
OPTIMISTIC_FOR: Final = timedelta(seconds=90)   # desired state at most this long
EVENT_COMMAND: Final = f"{DOMAIN}_command"

CLIMATE_TEMP_MIN: Final = 16.0
CLIMATE_TEMP_MAX: Final = 28.0
CLIMATE_TEMP_STEP: Final = 0.5
CLIMATE_TEMP_DEFAULT: Final = 22.0
DURATIONS: Final = (5, 10, 15, 20, 30)    # min, climate and heaters
DURATION_DEFAULT: Final = 15
FIXED_DURATION: Final = 15                # RW / RC / DF as the app
CHARGE_LIMIT_MIN: Final = 50              # SetSocDialog
DISCHARGE_LIMIT_MIN: Final = 20           # no app dialog (setDischargeSoc is never called)
DISCHARGE_LIMIT_MAX: Final = 90

SERVICE_REFRESH: Final = "refresh"
SERVICE_CLIMATE_START: Final = "climate_start"

# research recording (spec «Режим дослідження»)
CAPTURES_DIR: Final = "zeekr_cloud/captures"    # under /config
CAPTURES_KEEP_DAYS: Final = 180

SERVICE_MARK: Final = "mark"
ATTR_TEXT: Final = "text"
