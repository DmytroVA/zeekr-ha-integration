"""Options: add, remove and rename cars of the account (entry data + reload)."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr

from custom_components.zeekr_cloud.api import VehicleRef
from custom_components.zeekr_cloud.api.errors import ZeekrAuthError
from custom_components.zeekr_cloud.const import CONF_VEHICLES, DOMAIN

from .conftest import VIN

CLIENT = "custom_components.zeekr_cloud.api.legacy.LegacyZeekrClient"
VIN2 = "LVVDB21B8MD999999"
CAR = VehicleRef(vin=VIN, model="DC1E-A2", plate_no="A12345")
CAR2 = VehicleRef(vin=VIN2, model="BX1E-A2", plate_no="B1")


async def _vehicles_form(hass, entry):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    return await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "vehicles"})


async def _list(self):
    self.account.vehicles = [CAR, CAR2]
    return [CAR, CAR2]


async def test_add_second_car_and_rename(hass, entry, cloud):
    assert await hass.config_entries.async_setup(entry.entry_id)
    with patch(f"{CLIENT}.list_vehicles", _list):
        result = await _vehicles_form(hass, entry)
    assert result["step_id"] == "vehicles"
    assert result["description_placeholders"]["source"] == "vehicle-list"
    assert result["data_schema"]({})["vins"] == [VIN]          # configured = default
    result = await hass.config_entries.options.async_configure(result["flow_id"],
                                                               {"vins": [VIN, VIN2]})
    assert result["step_id"] == "name" and result["data_schema"]({})["name"] == "Zeekr 001"
    result = await hass.config_entries.options.async_configure(result["flow_id"],
                                                               {"name": "Перша"})
    assert result["data_schema"]({})["name"] == "Zeekr X"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.data[CONF_VEHICLES] == {VIN: {"name": "Перша"}, VIN2: {"name": "Zeekr X"}}
    assert entry.title == "Перша, Zeekr X"
    assert entry.state is ConfigEntryState.LOADED
    assert set(entry.runtime_data.coordinators) == {VIN, VIN2}
    names = sorted(d.name for d in dr.async_entries_for_config_entry(
        dr.async_get(hass), entry.entry_id))
    assert names == ["Zeekr X", "Перша"]


async def test_remove_car_drops_its_device(hass, entry, cloud):
    hass.config_entries.async_update_entry(entry, data={
        **entry.data, CONF_VEHICLES: {VIN: {"name": "Zeekr 001"}, VIN2: {"name": "Zeekr X"}}})
    assert await hass.config_entries.async_setup(entry.entry_id)
    reg = dr.async_get(hass)
    assert reg.async_get_device(identifiers={(DOMAIN, VIN2)})
    # the cloud list is not available (kicked jwt) -> stored + configured cars
    with patch(f"{CLIENT}.list_vehicles", side_effect=ZeekrAuthError("401", "kicked")):
        result = await _vehicles_form(hass, entry)
    assert result["description_placeholders"]["source"] == "—"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"vins": []})
    assert result["errors"] == {"base": "no_vehicle_selected"}
    result = await hass.config_entries.options.async_configure(result["flow_id"],
                                                               {"vins": [VIN]})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.data[CONF_VEHICLES] == {VIN: {"name": "Zeekr 001"}}
    assert reg.async_get_device(identifiers={(DOMAIN, VIN2)}) is None
    assert set(entry.runtime_data.coordinators) == {VIN}


async def test_unchanged_does_not_reload(hass, entry, cloud):
    assert await hass.config_entries.async_setup(entry.entry_id)
    runtime = entry.runtime_data
    with patch(f"{CLIENT}.list_vehicles", _list):
        result = await _vehicles_form(hass, entry)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"vins": [VIN]})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.runtime_data is runtime
