"""Reading the status document v2 (spec «Сутності — читання»; codes: zeekr-cloud docs/codes.md).

All values of the document are strings (``"74.0"``, ``"true"``, ``"0"``); absent fields are
not sent. These helpers turn them into Python values and derived states; ``None`` = unknown.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.util import dt as dt_util

from .coordinator import ZeekrData

EV = "electricVehicleStatus"
CLIMATE = "climateStatus"
SAFETY = "drivingSafetyStatus"
RUNNING = "runningStatus"
MAINT = "additionalMaintenanceStatus"
BASIC = "basic"

# Wheel / door / window suffixes of the cloud -> HA key suffix (Driver = front left).
POSITIONS: dict[str, str] = {
    "fl": "Driver",
    "fr": "Passenger",
    "rl": "DriverRear",
    "rr": "PassengerRear",
}

NO_TIME = 2046          # timeToFullyCharged / timeToTargetDisCharged ≥ 2046 = n/a
TEMP_STALE = timedelta(minutes=10)
FRAMELESS_DROP = (8, 12, 52)    # winPos for one upload while a door is open (R7e)


def raw(data: ZeekrData, section: str, field: str) -> str | None:
    value = data.section(section).get(field)
    if value is None or value == "":
        return None
    return str(value)


def num(data: ZeekrData, section: str, field: str) -> float | None:
    value = raw(data, section, field)
    try:
        return None if value is None else float(value)
    except ValueError:
        return None


def code(data: ZeekrData, section: str, field: str) -> int | None:
    value = num(data, section, field)
    return None if value is None else int(value)


def flag(data: ZeekrData, section: str, field: str) -> bool | None:
    value = raw(data, section, field)
    return None if value is None else value.lower() == "true"


def nonzero(value: float | None) -> float | None:
    """``0``/empty -> keep the previous value (as the app does for SoC and range)."""
    return None if not value else value


def minutes(value: float | None) -> float | None:
    return None if value is None or value >= NO_TIME else value


def ms_time(value: Any) -> datetime | None:
    try:
        return dt_util.utc_from_timestamp(int(value) / 1000)
    except (TypeError, ValueError):
        return None


# --- charging / V2L (codes.md «Зарядка і V2L», scenarios ac-charge.md, v2l.md, commands.md) ---

AC_CONNECTED = (1, 2, 3)        # statusOfChargerConnection: 1 station inactive, 2 plugged, 3 charging
AC_ERROR = (9, 10)              # connection error / plug not fully inserted
V2L_CONN = (5, 7)               # V2L adapter: 5 no output, 7 delivering (R7a)
DC_CONNECTED = (1, 3, 4, 5)
CHARGING = (2, 15, 16, 24, 28)
CHARGE_ERRORS = (11, 14, 18, 19, 20, 21, 22, 23, 27, 29)

CHARGE_STATES = [
    "disconnected", "waiting_station", "charging", "stopped_station", "stopped_car",
    "finished", "scheduled", "battery_conditioning", "v2l_active", "v2l_no_output",
    "v2l_finished", "error",
]


def ac_conn(data: ZeekrData) -> int:
    return code(data, EV, "statusOfChargerConnection") or 0


def dc_conn(data: ZeekrData) -> int:
    return code(data, EV, "dcDcConnectStatus") or 0


def charger_state(data: ZeekrData) -> int:
    return code(data, EV, "chargerState") or 0


def v2l_adapter(data: ZeekrData) -> bool:
    return ac_conn(data) in V2L_CONN or (code(data, EV, "disChargeConnectStatus") or 0) in V2L_CONN


def plugged_in(data: ZeekrData) -> bool:
    """Charge cable in: connector ≠ 0 and not the V2L adapter (5/7)."""
    return (ac_conn(data) not in (0, *V2L_CONN)) or dc_conn(data) != 0


def charging(data: ZeekrData) -> bool:
    return charger_state(data) in CHARGING


def v2l_active(data: ZeekrData) -> bool:
    return charger_state(data) == 8 or code(data, EV, "disChargeConnectStatus") == 7


def charge_state(data: ZeekrData) -> str | None:
    if not data.status:
        return None
    state, ac, dc = charger_state(data), ac_conn(data), dc_conn(data)
    if v2l_adapter(data) or state in (8, 9, 10, 12):
        if state == 12:
            return "error"
        if state in (9, 10):
            return "v2l_finished"
        if ac == 7 or code(data, EV, "disChargeConnectStatus") == 7:
            return "v2l_active"
        return "v2l_no_output" if state == 8 else "v2l_finished"
    if ac in AC_ERROR:
        return "error"
    if ac not in AC_CONNECTED and dc not in DC_CONNECTED:
        return "disconnected"       # the app ignores chargerState without a connector
    if state in CHARGING:
        return "charging"
    if state in CHARGE_ERRORS:
        return "error"
    if state in (0, 1, 7) and charge_scheduled(data):
        return "scheduled"          # chargeSts 1/2/4 comes ~3 min before chargerState 6 (I5)
    return {
        3: "stopped_station",       # + connector 1 (ac-charge.md 11)
        25: "stopped_car",          # RCS stop from the car / app (commands.md)
        4: "finished",
        26: "finished",
        5: "battery_conditioning",
        6: "scheduled",
    }.get(state, "waiting_station")  # idle with a cable: station gives no current yet


def charge_attrs(data: ZeekrData) -> dict[str, Any]:
    return {
        "charger_state": code(data, EV, "chargerState"),
        "charger_connection": code(data, EV, "statusOfChargerConnection"),
        "dc_connection": code(data, EV, "dcDcConnectStatus"),
        "discharge_connection": code(data, EV, "disChargeConnectStatus"),
    }


def qrvs_num(data: ZeekrData, field: str) -> float | None:
    """qrvs is read only with a cable/V2L adapter; without one there is no charging -> 0."""
    if data.qrvs is None:
        return 0.0 if data.status and not data.cable_or_v2l else None
    try:
        return float(data.qrvs[field])
    except (KeyError, TypeError, ValueError):
        return None


def v2l_power(data: ZeekrData) -> float | None:
    volt, amp = num(data, EV, "disChargeUAct"), num(data, EV, "disChargeIAct")
    return None if volt is None or amp is None else round(volt * amp, 1)


BATTERY_COLD = {1: "slightly_cold", 2: "cold", 3: "very_cold"}


def battery_cold(data: ZeekrData) -> str | None:
    level = code(data, EV, "hvTempLevel")
    return None if level is None else BATTERY_COLD.get(level, "normal")


def charge_scheduled(data: ZeekrData) -> bool | None:
    value = code(data, EV, "chargeSts")
    return None if value is None else value in (1, 2, 4)


def booking_attrs(data: ZeekrData) -> dict[str, Any]:
    booking = data.booking or {}
    return {"priority_to_soc": booking.get("priorityToSoc"),
            "windows": [{k: s.get(k) for k in ("id", "sts", "startTime", "endTime")}
                        for s in booking.get("settings") or [] if isinstance(s, dict)]}


# --- body ---------------------------------------------------------------------

def doors_closed(data: ZeekrData) -> bool:
    return all(code(data, SAFETY, f"doorOpenStatus{p}") != 1 for p in POSITIONS.values())


def window(data: ZeekrData, pos: str) -> float | None:
    return num(data, CLIMATE, f"winPos{POSITIONS[pos]}")


def windows_open(data: ZeekrData) -> bool | None:
    """Any window open — only with all doors closed (an open door drops frameless glass)."""
    values = [window(data, p) for p in POSITIONS]
    if all(v is None for v in values) or not doors_closed(data):
        return None                 # keep the previous state
    return any(v for v in values if v is not None)


def frameless_drop(data: ZeekrData, pos: str) -> bool:
    value = window(data, pos)
    return not doors_closed(data) and value is not None and int(value) in FRAMELESS_DROP


def eq(data: ZeekrData, section: str, field: str, *codes: int) -> bool | None:
    value = code(data, section, field)
    return None if value is None else value in codes


# --- car state ----------------------------------------------------------------

USAGE_MODES = {0: "asleep", 1: "awake", 2: "occupied", 13: "ready"}
GEARS = {0: "p", 1: "r", 2: "n", 3: "d"}


def usage_mode(data: ZeekrData) -> str | None:
    value = code(data, BASIC, "usageMode")
    return None if value is None else USAGE_MODES.get(value, str(value))


def gear(data: ZeekrData) -> str | None:
    value = code(data, "drivingBehaviourStatus", "gearAutoStatus")
    return None if value is None else GEARS.get(value)


def interior_temp_attrs(data: ZeekrData) -> dict[str, Any]:
    updated = ms_time(raw(data, CLIMATE, "temperatureUpdateTime"))
    return {"updated": updated.isoformat() if updated else None,
            "stale": updated is None or dt_util.utcnow() - updated > TEMP_STALE}


# --- maintenance --------------------------------------------------------------

def tyre_warnings(data: ZeekrData) -> dict[str, int | None]:
    out: dict[str, int | None] = {}
    for pos, suffix in POSITIONS.items():
        out[f"pressure_{pos}"] = code(data, MAINT, f"tyrePreWarning{suffix}")
        out[f"temperature_{pos}"] = code(data, MAINT, f"tyreTempWarning{suffix}")
    return out


def tyre_warning(data: ZeekrData) -> bool | None:
    values = [v for v in tyre_warnings(data).values() if v is not None]
    return None if not values else any(values)


def storage_box(data: ZeekrData) -> str | None:
    boxes = data.section(CLIMATE).get("storageBoxStatus")
    if not isinstance(boxes, list) or not boxes:
        return None
    return ",".join(f"{b.get('id')}:{b.get('status')}" for b in boxes if isinstance(b, dict))


# --- controls: the car's state of what a command changes (commands.md) -----------

# ZAF seat position -> (status field of the heat level, of the ventilation level)
SEATS: dict[str, tuple[str, str, str | None]] = {
    # key suffix: (ZAF position, heat field, vent field)
    "driver": ("11", "drvHeatLv", "drvVentDetail"),
    "passenger": ("19", "passHeatLv", "passVentDetail"),
    "rear_left": ("21", "rlHeatLv", None),
    "rear_right": ("29", "rrHeatLv", None),
}
LEVEL_OFF = "off"
LEVELS = [LEVEL_OFF, "1", "2", "3"]


def seat_level(data: ZeekrData, field: str) -> str | None:
    """Heat/vent level: ``0`` and ``7`` = off, 1–3 = level (codes.md)."""
    value = code(data, CLIMATE, field)
    if value is None:
        return None
    return str(value) if value in (1, 2, 3) else LEVEL_OFF


def climate_on(data: ZeekrData) -> bool | None:
    return flag(data, CLIMATE, "preClimateActive")


def climate_target(data: ZeekrData) -> float | None:
    """``currentTemperature`` — the car's set temperature; 0 = climate off."""
    return nonzero(num(data, CLIMATE, "currentTemperature"))


def wheel_heat(data: ZeekrData) -> bool | None:
    value = code(data, CLIMATE, "steerWhlHeatingSts")
    return None if value is None else value == 1


def defrost(data: ZeekrData) -> bool | None:
    return flag(data, CLIMATE, "defrost")


def locked(data: ZeekrData) -> bool | None:
    """``centralLockingStatus`` ``0`` = unlocked, other = locked."""
    value = code(data, SAFETY, "centralLockingStatus")
    return None if value is None else value != 0


def windows_closed(data: ZeekrData) -> bool | None:
    values = [window(data, p) for p in POSITIONS]
    if any(v is None for v in values):
        return None
    return all(v == 0 for v in values)


def sentry(data: ZeekrData) -> bool | None:
    value = code(data, BASIC, "vstdModeStatus")
    return None if value is None else value in (1, 2, 3, 4)


def battery_heat(data: ZeekrData) -> bool | None:
    return flag(data, EV, "hvBatteryPreHeatingActive")


def limit(reply: dict[str, Any] | None) -> float | None:
    """``getLatestSoc`` / ``getLatestDischargeSoc`` ``soc`` is % × 10; 0 = not set."""
    try:
        value = int((reply or {})["soc"]) / 10
    except (KeyError, TypeError, ValueError):
        return None
    return value or None


# --- car charge schedule (getBookingCharge; codes.md «Зарядка за розкладом») --------

def booking_row(data: ZeekrData, window: int) -> dict[str, Any] | None:
    for row in (data.booking or {}).get("settings") or []:
        if isinstance(row, dict) and str(row.get("id")) == str(window):
            return row
    return None


def booking_on(data: ZeekrData, window: int) -> bool | None:
    row = booking_row(data, window)
    return None if row is None else str(row.get("sts")) == "1"


def booking_time(data: ZeekrData, window: int, field: str) -> str | None:
    row = booking_row(data, window)
    return None if row is None else row.get(field)


def booking_to_limit(data: ZeekrData) -> bool | None:
    if not data.booking or "priorityToSoc" not in data.booking:
        return None
    return str(data.booking["priorityToSoc"]).lower() in ("true", "1")
