"""Read entities (I2) on a real status document (AC charging, 2026-11-25; coordinates replaced)."""

from __future__ import annotations

import copy
import json
import time
from pathlib import Path

import pytest
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.helpers import entity_registry as er

from custom_components.zeekr_cloud import values
from custom_components.zeekr_cloud.binary_sensor import BINARY_SENSORS
from custom_components.zeekr_cloud.coordinator import ZeekrData
from custom_components.zeekr_cloud.sensor import SENSORS

from .conftest import VIN

DOC = json.loads((Path(__file__).parent / "fixtures" / "status_ac_charging.json").read_text())


def doc(**changes) -> dict:
    """Fixture doc, fresh, with ``section__field=value`` changes."""
    out = copy.deepcopy(DOC)
    out["updateTime"] = int((time.time() - 30) * 1000)
    out["climateStatus"]["temperatureUpdateTime"] = str(out["updateTime"])
    for name, value in changes.items():
        section, field = name.split("__")
        out[section][field] = value
    return out


async def _setup(hass, entry, cloud, status):
    cloud.status = status
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.coordinators[VIN]


async def _refresh(hass, coord, cloud, status):
    cloud.status = status
    await coord.async_refresh()
    await hass.async_block_till_done()


def st(hass, entity_id):
    return hass.states.get(entity_id)


async def test_entities_on_ac_charging(hass, entry, cloud):
    cloud.replies["qrvs"] = {"chargerState": "2", "chargePower": "3.0", "chargeSpeed": "18"}
    await _setup(hass, entry, cloud, doc())
    reg = er.async_get(hass)
    ours = [e for e in er.async_entries_for_config_entry(reg, entry.entry_id)
            if e.domain in ("sensor", "binary_sensor", "device_tracker")]
    assert len(ours) == len(SENSORS) + len(BINARY_SENSORS) + 2   # + location, distance since charging
    assert all(e.unique_id.startswith(f"{VIN}_") for e in ours)
    assert reg.async_get("sensor.zeekr_001_tyre_temperature_front_left").disabled_by is not None
    assert reg.async_get("sensor.zeekr_001_code_carmode").entity_category == "diagnostic"

    expect = {
        "sensor.zeekr_001_battery": "38.2",
        "sensor.zeekr_001_range": "188.0",
        "sensor.zeekr_001_charging_state": "charging",
        "sensor.zeekr_001_charging_current": "14.0",
        "sensor.zeekr_001_charging_voltage": "214.8",
        "sensor.zeekr_001_charging_power": "3.0",
        "sensor.zeekr_001_time_to_full": "733.0",
        "sensor.zeekr_001_cold_battery": "normal",
        "sensor.zeekr_001_v2l_power": "0.0",
        "sensor.zeekr_001_v2l_time_to_discharge_limit": STATE_UNKNOWN,
        "sensor.zeekr_001_interior_temperature": "7.7",
        "sensor.zeekr_001_interior_pm2_5": "2.0",
        "sensor.zeekr_001_usage_mode": "awake",
        "sensor.zeekr_001_gear": "p",
        "sensor.zeekr_001_odometer": "18055.0",
        "sensor.zeekr_001_trip_b": "0.0",
        "sensor.zeekr_001_average_consumption": "31.6",
        "sensor.zeekr_001_tyre_pressure_front_right": "282.838",
        "sensor.zeekr_001_distance_to_service": "10503.0",
        "sensor.zeekr_001_days_to_service": "180.0",
        "binary_sensor.zeekr_001_charge_cable": STATE_ON,
        "binary_sensor.zeekr_001_charging": STATE_ON,
        "binary_sensor.zeekr_001_charge_port_lid": STATE_ON,
        "binary_sensor.zeekr_001_v2l_delivering": STATE_OFF,
        "binary_sensor.zeekr_001_door_front_left": STATE_OFF,
        "binary_sensor.zeekr_001_trunk": STATE_OFF,
        "binary_sensor.zeekr_001_trunk_lock": STATE_OFF,
        "binary_sensor.zeekr_001_hood": STATE_OFF,
        "binary_sensor.zeekr_001_windows_open": STATE_OFF,
        "binary_sensor.zeekr_001_awake": STATE_ON,
        "binary_sensor.zeekr_001_tyre_warning": STATE_OFF,
    }
    assert {k: st(hass, k).state for k in expect} == expect
    assert st(hass, "sensor.zeekr_001_charging_state").attributes["charger_connection"] == 3
    assert st(hass, "sensor.zeekr_001_interior_temperature").attributes["stale"] is False
    tracker = st(hass, "device_tracker.zeekr_001_location")
    assert (tracker.attributes["latitude"], tracker.attributes["longitude"]) == (30.1, 120.2)
    assert tracker.attributes["pos_trusted"] is True
    assert st(hass, "sensor.zeekr_001_last_update").state != STATE_UNKNOWN


async def test_keep_last_and_unknowns(hass, entry, cloud):
    coord = await _setup(hass, entry, cloud, doc())
    # SoC/range 0 -> keep (as the app); 2047 -> unknown; no cable -> 0 kW, qrvs not read
    status = doc(electricVehicleStatus__chargeLevel="0",
                 electricVehicleStatus__distanceToEmptyOnBatteryOnly="0",
                 electricVehicleStatus__timeToFullyCharged="2047",
                 electricVehicleStatus__statusOfChargerConnection="0",
                 electricVehicleStatus__disChargeConnectStatus="0",
                 electricVehicleStatus__chargerState="0")
    await _refresh(hass, coord, cloud, status)
    assert st(hass, "sensor.zeekr_001_battery").state == "38.2"
    assert st(hass, "sensor.zeekr_001_range").state == "188.0"
    assert st(hass, "sensor.zeekr_001_time_to_full").state == STATE_UNKNOWN
    assert st(hass, "sensor.zeekr_001_charging_power").state == "0.0"
    assert st(hass, "sensor.zeekr_001_charging_state").state == "disconnected"
    assert st(hass, "binary_sensor.zeekr_001_charge_cable").state == STATE_OFF

    # open door drops the frameless glass to 8 % -> "windows open" keeps its state
    status = doc(drivingSafetyStatus__doorOpenStatusDriver="1", climateStatus__winPosDriver="8")
    await _refresh(hass, coord, cloud, status)
    assert st(hass, "binary_sensor.zeekr_001_door_front_left").state == STATE_ON
    assert st(hass, "binary_sensor.zeekr_001_windows_open").state == STATE_OFF
    # doors closed, window really open
    await _refresh(hass, coord, cloud, doc(climateStatus__winPosPassenger="100"))
    assert st(hass, "binary_sensor.zeekr_001_windows_open").state == STATE_ON


async def test_untrusted_position_keeps_last(hass, entry, cloud):
    coord = await _setup(hass, entry, cloud, doc())
    status = doc()
    status["basic"]["position"] = {"latitude": "1.0", "longitude": "2.0", "posCanBeTrusted": "false"}
    await _refresh(hass, coord, cloud, status)
    tracker = st(hass, "device_tracker.zeekr_001_location")
    assert (tracker.attributes["latitude"], tracker.attributes["longitude"]) == (30.1, 120.2)
    assert tracker.attributes["pos_trusted"] is False


@pytest.mark.parametrize(("conn", "dc", "state", "expected"), [
    ("0", "0", "0", "disconnected"),
    ("0", "0", "4", "disconnected"),          # the app ignores chargerState without a connector
    ("2", "0", "0", "waiting_station"),       # cable just plugged in (ac-charge.md 22:50)
    ("1", "0", "3", "stopped_station"),       # station took the current away
    ("3", "0", "2", "charging"),
    ("2", "0", "25", "stopped_car"),          # RCS stop (commands.md)
    ("2", "0", "4", "finished"),              # SoC limit reached
    ("2", "0", "6", "scheduled"),
    ("2", "0", "5", "battery_conditioning"),
    ("9", "0", "0", "error"),
    ("0", "3", "15", "charging"),             # DC
    ("7", "0", "8", "v2l_active"),            # R7a
    ("5", "0", "8", "v2l_no_output"),         # output dropped, chargerState stays 8
    ("5", "0", "9", "v2l_finished"),          # stopped on the screen
])
def test_charge_state_map(conn, dc, state, expected):
    data = ZeekrData(status={"electricVehicleStatus": {
        "statusOfChargerConnection": conn, "disChargeConnectStatus": conn,
        "dcDcConnectStatus": dc, "chargerState": state}})
    assert values.charge_state(data) == expected
    assert values.plugged_in(data) is (expected not in ("disconnected",) and conn not in "57")


def test_v2l_values():
    data = ZeekrData(status=doc(electricVehicleStatus__disChargeUAct="220.0",
                                electricVehicleStatus__disChargeIAct="10.5",
                                electricVehicleStatus__chargerState="8",
                                electricVehicleStatus__statusOfChargerConnection="7",
                                electricVehicleStatus__disChargeConnectStatus="7",
                                electricVehicleStatus__timeToTargetDisCharged="1400"))
    assert values.v2l_power(data) == 2310.0
    assert values.v2l_active(data) and not values.plugged_in(data) and not values.charging(data)
    assert values.minutes(values.num(data, "electricVehicleStatus", "timeToTargetDisCharged")) == 1400


async def test_distance_since_charging(hass, entry, cloud):
    coord = await _setup(hass, entry, cloud, doc())          # cable in, odometer 18055
    assert hass.states.get("sensor.zeekr_001_distance_since_charging").state == "0.0"
    unplugged = {"electricVehicleStatus__statusOfChargerConnection": "0",
                 "electricVehicleStatus__disChargeConnectStatus": "0",
                 "electricVehicleStatus__chargerState": "0"}
    await _refresh(hass, coord, cloud, doc(**unplugged, additionalMaintenanceStatus__odometer="18162"))
    state = hass.states.get("sensor.zeekr_001_distance_since_charging")
    assert state.state == "107.0" and state.attributes["odometer_at_charge"] == 18055.0
    # plugged in again -> starts over from the odometer at unplugging
    await _refresh(hass, coord, cloud, doc(additionalMaintenanceStatus__odometer="18162"))
    await _refresh(hass, coord, cloud, doc(**unplugged, additionalMaintenanceStatus__odometer="18170"))
    assert hass.states.get("sensor.zeekr_001_distance_since_charging").state == "8.0"
