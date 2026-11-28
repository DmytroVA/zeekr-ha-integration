"""Controls (I3): request shapes, queue, ZAF merging, verdicts, desired state, services."""

from __future__ import annotations

import asyncio

import pytest
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr

from custom_components.zeekr_cloud.const import (
    DOMAIN,
    EVENT_COMMAND,
    PATH_CHARGE_CONTROL,
    PATH_CONTROL,
)

from .conftest import VIN
from .test_entities import doc


async def _setup(hass, entry, cloud, status=None):
    cloud.status = status or doc()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.coordinators[VIN]


async def _drain(hass, coord):
    for _ in range(500):
        worker = coord.commands._worker
        if worker is None or worker.done():
            break
        await asyncio.sleep(0.01)
    await hass.async_block_till_done()


def _params(body) -> dict:
    return {p["key"]: p["value"] for p in body["setting"]["serviceParameters"]}


@pytest.fixture
def events(hass):
    seen = []
    hass.bus.async_listen(EVENT_COMMAND, lambda e: seen.append(e.data))
    return seen


async def _call(hass, domain, service, entity_id, **data):
    await hass.services.async_call(domain, service, {"entity_id": entity_id, **data},
                                   blocking=True)


async def test_climate_seat_wheel_merge_into_one_zaf(hass, entry, cloud, events):
    coord = await _setup(hass, entry, cloud)
    await _call(hass, "select", "select_option", "select.zeekr_001_climate_and_heaters_duration",
                option="10")
    await _call(hass, "number", "set_value", "number.zeekr_001_climate_temperature", value=23.5)
    assert cloud.posts == []                  # settings send nothing while climate is off
    await _call(hass, "switch", "turn_on", "switch.zeekr_001_climate")
    await _call(hass, "select", "select_option", "select.zeekr_001_seat_heating_driver",
                option="2")
    await _call(hass, "switch", "turn_on", "switch.zeekr_001_steering_wheel_heating")
    await _drain(hass, coord)
    assert len(cloud.posts) == 1
    path, body = cloud.posts[0]
    assert path == PATH_CONTROL and body["serviceId"] == "ZAF" and body["command"] == ""
    assert _params(body) == {
        "AC": True, "AC.temp": "23.5", "AC.duration": 10,
        "SH.11": True, "SH.11.level": "2", "SH.11.duration": 10,
        "SW": True, "SW.level": "3", "SW.duration": 10}
    assert [e["result"] for e in events] == ["done"]
    # verdict 1 -> desired state until the car uploads a change (≤ 90 s)
    assert hass.states.get("switch.zeekr_001_climate").state == STATE_ON
    assert hass.states.get("select.zeekr_001_seat_heating_driver").state == "2"
    # the car uploads: climate on, seat still 0 -> climate from the car, seat keeps desired
    status = doc(climateStatus__preClimateActive="true")
    cloud.status = status
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("switch.zeekr_001_climate").state == STATE_ON
    assert hass.states.get("select.zeekr_001_seat_heating_driver").state == "2"
    # temperature change while the climate runs -> ZAF AC with the new temperature
    await _call(hass, "number", "set_value", "number.zeekr_001_climate_temperature", value=21)
    await _drain(hass, coord)
    assert _params(cloud.posts[1][1]) == {"AC": True, "AC.temp": "21.0", "AC.duration": 10}


async def test_queue_runs_one_command_at_a_time(hass, entry, cloud, events):
    coord = await _setup(hass, entry, cloud)
    cloud.verdicts = ["2", "1"]
    await _call(hass, "lock", "unlock", "lock.zeekr_001_locks")
    await _call(hass, "switch", "turn_on", "switch.zeekr_001_sentry_mode")
    await _call(hass, "button", "press", "button.zeekr_001_flash_lights")
    await _drain(hass, coord)
    bodies = [b for _p, b in cloud.posts]
    assert [(b["serviceId"], b.get("command")) for b in bodies] == [
        ("RDU", "start"), ("RSM", "start"), ("RHL", "")]
    assert _params(bodies[0]) == {"door": "all"}
    assert _params(bodies[1]) == {"rsm": "6"}
    assert _params(bodies[2]) == {"rhl": "light-flash"}
    # each POST only after the verdict of the previous one
    calls = [c for c in cloud.calls if c == "command"]
    assert len(calls) == 3
    assert [e["result"] for e in events] == ["rejected", "done", "done"]
    # rejected unlock -> car state (locked) at once; sentry -> desired on
    assert hass.states.get("lock.zeekr_001_locks").state == "locked"
    assert hass.states.get("switch.zeekr_001_sentry_mode").state == STATE_ON


async def test_cloud_refusal_is_an_error(hass, entry, cloud, events):
    coord = await _setup(hass, entry, cloud)
    cloud.post_code = "046111"
    await _call(hass, "switch", "turn_on", "switch.zeekr_001_battery_preconditioning")
    await _drain(hass, coord)
    path, body = cloud.posts[0]
    assert body == {"serviceId": "ZAN", "command": "start"}     # no ``setting`` (app)
    assert events[0]["result"] == "error" and "046111" in events[0]["detail"]
    assert hass.states.get("switch.zeekr_001_battery_preconditioning").state == STATE_OFF


async def test_charging_controls(hass, entry, cloud):
    coord = await _setup(hass, entry, cloud)          # AC charging document
    assert hass.states.get("switch.zeekr_001_charging").state == STATE_ON
    assert hass.states.get("switch.zeekr_001_v2l").state == STATE_UNAVAILABLE   # no adapter
    assert hass.states.get("number.zeekr_001_charge_limit").state == "90.0"     # soc 900
    await _call(hass, "switch", "turn_off", "switch.zeekr_001_charging")
    await _call(hass, "number", "set_value", "number.zeekr_001_charge_limit", value=85)
    await _drain(hass, coord)
    assert [(p, b["command"], _params(b)) for p, b in cloud.posts] == [
        (PATH_CHARGE_CONTROL, "stop", {"rcs.terminate": "1"}),
        (PATH_CHARGE_CONTROL, "start", {"soc": "850", "rcs.setting": "1", "altCurrent": "1"})]
    assert hass.states.get("number.zeekr_001_charge_limit").state == "85.0"
    # the limit is read again on the next cycle
    cloud.calls.clear()
    cloud.replies["soc"] = {"soc": "850"}
    await coord.async_refresh()
    assert "soc" in cloud.calls
    # no cable -> charging switch unavailable
    cloud.status = doc(electricVehicleStatus__statusOfChargerConnection="0",
                       electricVehicleStatus__disChargeConnectStatus="0",
                       electricVehicleStatus__chargerState="0")
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("switch.zeekr_001_charging").state == STATE_UNAVAILABLE


async def test_windows_and_buttons(hass, entry, cloud):
    coord = await _setup(hass, entry, cloud)
    assert hass.states.get("cover.zeekr_001_windows").state == "closed"
    await _call(hass, "cover", "open_cover", "cover.zeekr_001_windows")
    await _call(hass, "button", "press", "button.zeekr_001_windows_ventilation")
    await _call(hass, "button", "press", "button.zeekr_001_unlock_trunk")
    await _call(hass, "button", "press", "button.zeekr_001_rapid_warm_up")
    await _drain(hass, coord)
    got = [(b["serviceId"], b.get("command"), _params(b)) for _p, b in cloud.posts]
    assert got == [
        ("RWS", "start", {"target": "window"}),
        ("RWS", "start", {"target": "ventilate"}),
        ("RDU", "start", {"target": "trunk"}),
        ("ZAF", "", {"RW": True, "RW.duration": 15}),
    ]
    assert hass.states.get("cover.zeekr_001_windows").state == "open"


async def test_climate_start_service_one_zaf(hass, entry, cloud):
    coord = await _setup(hass, entry, cloud)
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, VIN)})
    await hass.services.async_call(DOMAIN, "climate_start", {
        "device_id": device.id, "temperature": 24, "duration": 20,
        "seat_heat_driver": 3, "seat_vent_passenger": 1, "seat_heat_rear_left": 0,
        "steering_wheel_heat": True, "defrost": True}, blocking=True)
    await _drain(hass, coord)
    assert len(cloud.posts) == 1
    assert _params(cloud.posts[0][1]) == {
        "AC": True, "AC.temp": "24.0", "AC.duration": 20,
        "SH.11": True, "SH.11.level": "3", "SH.11.duration": 20,
        "SV.19": True, "SV.19.level": "1", "SV.19.duration": 20,
        "SW": True, "SW.level": "3", "SW.duration": 20,
        "DF": True, "DF.level": "2", "DF.duration": 15}
    # one car -> device may be omitted; refresh works without it
    await hass.services.async_call(DOMAIN, "climate_start", {}, blocking=True)
    await _drain(hass, coord)
    assert _params(cloud.posts[1][1]) == {"AC": True, "AC.temp": "22.0", "AC.duration": 15}
    cloud.calls.clear()
    await hass.services.async_call(DOMAIN, "refresh", {}, blocking=True)
    await hass.async_block_till_done()
    assert "status" in cloud.calls
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "refresh", {"device_id": "nope"}, blocking=True)


async def test_seat_off_and_recording(hass, entry, cloud, tmp_path):
    coord = await _setup(hass, entry, cloud,
                         doc(climateStatus__passHeatLv="2", climateStatus__drvVentDetail="7"))
    assert hass.states.get("select.zeekr_001_seat_heating_passenger").state == "2"
    assert hass.states.get("select.zeekr_001_seat_ventilation_driver").state == "off"  # 7 = off
    await _call(hass, "select", "select_option", "select.zeekr_001_seat_heating_passenger",
                option="off")
    await _drain(hass, coord)
    assert _params(cloud.posts[0][1]) == {"SH.19": False}
    text = "".join(p.read_text() for p in (tmp_path / "zeekr_cloud" / "captures" / VIN).glob("*.jsonl"))
    assert '"type":"command"' in text and '"result":"done"' in text


async def test_charge_schedule_one_zaz_with_whole_schedule(hass, entry, cloud, events):
    await hass.config.async_set_time_zone("Europe/Kyiv")
    coord = await _setup(hass, entry, cloud)
    assert hass.states.get("switch.zeekr_001_charge_schedule_1").state == STATE_OFF
    # the car keeps China time (UTC+8): its 22:00 is 16:00 in Kyiv (winter, UTC+2)
    assert hass.states.get("time.zeekr_001_charge_schedule_1_start").state == "16:00:00"
    assert hass.states.get("switch.zeekr_001_charge_schedule_1").attributes["start_car_utc8"] == "22:00:00"
    # start, end and "on" within 1.5 s -> ONE setBookingCharge with the whole schedule
    await hass.services.async_call("time", "set_value", {
        "entity_id": "time.zeekr_001_charge_schedule_1_start", "time": "23:00"}, blocking=True)
    await hass.services.async_call("time", "set_value", {
        "entity_id": "time.zeekr_001_charge_schedule_1_end", "time": "07:00"}, blocking=True)
    await _call(hass, "switch", "turn_on", "switch.zeekr_001_charge_schedule_1")
    await _drain(hass, coord)
    assert len(cloud.posts) == 1
    path, body = cloud.posts[0]
    assert path.endswith("/charge/setBookingCharge")
    assert body == {"serviceId": "ZAZ", "bookingDetailSetting": {"priorityToSoc": False, "settings": [
        {"id": 1, "sts": 1, "startTime": "05:00:00", "endTime": "13:00:00"},
        {"id": 2, "sts": 0, "startTime": "22:00:00", "endTime": "06:00:00"}]}}
    assert events[0]["result"] == "done" and events[0]["service"] == "ZAZ"
    assert hass.states.get("switch.zeekr_001_charge_schedule_1").state == STATE_ON
    assert hass.states.get("time.zeekr_001_charge_schedule_1_start").state == "23:00:00"
    # a later change keeps the first one (built from the schedule the car accepted)
    await _call(hass, "switch", "turn_on", "switch.zeekr_001_charge_schedule_to_the_limit")
    await _drain(hass, coord)
    assert cloud.posts[1][1]["bookingDetailSetting"]["settings"][0] == {
        "id": 1, "sts": 1, "startTime": "05:00:00", "endTime": "13:00:00"}
    assert cloud.posts[1][1]["bookingDetailSetting"]["priorityToSoc"] is True


def test_scheduled_before_charger_state_6():
    from custom_components.zeekr_cloud import values
    from custom_components.zeekr_cloud.coordinator import ZeekrData
    data = ZeekrData(status={"electricVehicleStatus": {
        "statusOfChargerConnection": "1", "disChargeConnectStatus": "1",
        "dcDcConnectStatus": "0", "chargerState": "0", "chargeSts": "1"}})
    assert values.charge_state(data) == "scheduled"
