"""Requests of the agreed control rows 1–22 (spec «Керування»), as app 5.0.8 sends them.

Each builder returns a real command; the number in the comment is the spec row.
"""

from __future__ import annotations

from .commands import Command, Param, kv, rc, rcs, zaf_zone
from .const import FIXED_DURATION

Zones = dict[str, list[Param]]


# --- ZAF zones (rows 1–9; merged into one ZAF by the queue) --------------------------

def rapid_warm() -> Zones:                                       # 1
    return {"RW": [kv("RW", True), kv("RW.duration", FIXED_DURATION)]}


def rapid_cool() -> Zones:                                       # 2
    return {"RC": [kv("RC", True), kv("RC.duration", FIXED_DURATION)]}


def climate(on: bool, temp: float = 22.0, duration: int = 15) -> Zones:   # 3, 4
    if not on:
        return {"AC": [kv("AC", False)]}
    return {"AC": [kv("AC", True), kv("AC.temp", f"{temp:.1f}"), kv("AC.duration", duration)]}


def seat_heat(pos: str, level: str | None, duration: int) -> Zones:        # 6
    return zaf_zone(f"SH.{pos}", level is not None, level, duration)


def seat_vent(pos: str, level: str | None, duration: int) -> Zones:        # 7
    return zaf_zone(f"SV.{pos}", level is not None, level, duration)


def wheel_heat(on: bool, duration: int) -> Zones:                          # 8
    return zaf_zone("SW", on, "3", duration)          # app: SW.level always "3"


def defrost(on: bool) -> Zones:                                            # 9
    return zaf_zone("DF", on, "2", FIXED_DURATION)    # app: fixed level 2, 15 min


# --- other services (one at a time in the queue) --------------------------------

def unlock_all() -> Command:                                     # 10
    return rc("RDU", "start", [kv("door", "all")], "Unlock all doors and the trunk")


def lock_all() -> Command:                                       # 10
    return rc("RDL", "stop", [kv("door", "all")], "Lock")


def unlock_driver() -> Command:                                  # 11 ⏸
    return rc("RDU", "start", [kv("door", "front-left")], "Unlock the driver's door")


def unlock_trunk() -> Command:                                   # 12
    return rc("RDU", "start", [kv("target", "trunk")], "Unlock the trunk")


def windows_open() -> Command:                                   # 13
    return rc("RWS", "start", [kv("target", "window")], "Open all windows")


def windows_close() -> Command:                                  # 13, also closes row 14
    return rc("RWS", "stop", [kv("target", "window")], "Close all windows")


def windows_vent() -> Command:                                   # 14
    return rc("RWS", "start", [kv("target", "ventilate")], "Windows: ventilation gap")


def flash() -> Command:                                          # 15
    return rc("RHL", "", [kv("rhl", "light-flash")], "Flash the lights")


def horn_flash() -> Command:                                     # 16
    return rc("RHL", "", [kv("rhl", "horn-light-flash")], "Flash the lights and honk")


def sentry(on: bool) -> Command:                                 # 17
    return rc("RSM", "start" if on else "stop", [kv("rsm", "6")],
              "Sentry mode on" if on else "Sentry mode off")


def battery_heat(on: bool) -> Command:                           # 18: no ``setting`` (app)
    return rc("ZAN", "start" if on else "stop", None,
              "Battery preconditioning on" if on else "Battery preconditioning off")


def charging(on: bool) -> Command:                               # 19
    if on:
        return rcs("start", [kv("rcs.restart", "1")], "Start charging")
    return rcs("stop", [kv("rcs.terminate", "1")], "Stop charging")


def charge_limit(percent: int) -> Command:                       # 20
    return rcs("start", [kv("soc", str(percent * 10)), kv("rcs.setting", "1"),
                         kv("altCurrent", "1")], f"Charge limit {percent} %")


def v2l(on: bool) -> Command:                                    # 21 ⏸
    if on:
        return rcs("start", [kv("rcs.restart", "2")], "V2L on")
    return rcs("stop", [kv("rcs.terminate", "2")], "V2L off")


def discharge_limit(percent: int) -> Command:                    # 22 ⏸
    return rcs("start", [kv("soc", str(percent * 10)), kv("rcs.setting", "2"),
                         kv("altCurrent", "1")], f"V2L discharge limit {percent} %")
