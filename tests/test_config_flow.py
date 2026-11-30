"""Config flow: SMS login, token transfer, reauth, options."""

from __future__ import annotations

import json
from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
import pytest

from custom_components.zeekr_cloud.api import VehicleRef
from custom_components.zeekr_cloud.api.errors import ZeekrApiError, ZeekrAuthError
from custom_components.zeekr_cloud.const import CONF_ACCOUNT, CONF_VEHICLES, DOMAIN

from .conftest import VIN, account_data

CLIENT = "custom_components.zeekr_cloud.config_flow.LegacyZeekrClient"
CAR = VehicleRef(vin=VIN, model="DC1E-A2", plate_no="A12345", os_version="7.2.5e")


@pytest.fixture(autouse=True)
def no_setup():
    with patch("custom_components.zeekr_cloud.async_setup_entry", return_value=True):
        yield


async def _menu(hass, choice, source=config_entries.SOURCE_USER, flow_id=None):
    if flow_id is None:
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": source})
        assert result["type"] is FlowResultType.MENU
        flow_id = result["flow_id"]
    return await hass.config_entries.flow.async_configure(flow_id, {"next_step_id": choice})


async def _name(hass, result, name=None):
    """Name step: default «Zeekr 001», the plate is only a hint."""
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "name", result
    assert result["description_placeholders"]["plate"]
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {} if name is None else {"name": name})


async def test_sms_login(hass):
    async def authenticate(self, code):
        assert code == "1234"
        self.account.tokens.access_token, self.account.tokens.refresh_token = "AT", "RT"
        self.account.vehicles = [CAR]
        return [CAR]

    with patch(f"{CLIENT}.send_sms", autospec=True) as sms, \
         patch(f"{CLIENT}.authenticate", authenticate):
        result = await _menu(hass, "sms")
        assert result["step_id"] == "sms"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"mobile": "+86 138 0000 0000", "region_code": "+86"})
        assert result["step_id"] == "code"
        assert sms.call_args.args[0].account.mobile == "13800000000"
        result = await hass.config_entries.flow.async_configure(result["flow_id"],
                                                                {"sms_code": " 1234 "})
        assert result["description_placeholders"]["plate"] == "A12345"
        result = await _name(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Zeekr 001"
    assert result["data"][CONF_VEHICLES] == {VIN: {"name": "Zeekr 001"}}
    uid = result["result"].unique_id
    assert uid and "13800000000" not in uid
    acc = result["data"][CONF_ACCOUNT]
    assert acc["tokens"]["refresh_token"] == "RT" and "secrets" not in acc
    assert acc["device"]["device_id"] and acc["mobile"] == "13800000000"
    assert result["options"] == {"research": "off"}   # recording is opt-in


async def test_sms_refused_and_bad_code(hass):
    with patch(f"{CLIENT}.send_sms", side_effect=ZeekrApiError("1", "no")):
        result = await _menu(hass, "sms")
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"mobile": "13800000000", "region_code": "+86"})
    assert result["errors"] == {"base": "sms_failed"}
    with patch(f"{CLIENT}.send_sms"), \
         patch(f"{CLIENT}.authenticate", side_effect=ZeekrApiError("2", "bad")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"mobile": "13800000000", "region_code": "+86"})
        result = await hass.config_entries.flow.async_configure(result["flow_id"],
                                                                {"sms_code": "0000"})
    assert result["step_id"] == "code" and result["errors"] == {"base": "invalid_code"}


async def test_token_transfer(hass):
    raw = account_data()
    raw["secrets"] = {"app_secret": ""}          # account.json carries more than we keep
    raw["vehicles"] = [{"vin": VIN}]             # old account.json: VIN only
    with patch(f"{CLIENT}.list_vehicles", return_value=[CAR]) as lv, \
         patch(f"{CLIENT}.get_status", return_value={}) as st:
        result = await _menu(hass, "tokens")
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"tokens_json": json.dumps(raw)})
        result = await _name(hass, result, "My Zeekr")
    assert result["data"][CONF_VEHICLES][VIN]["name"] == "My Zeekr"
    assert result["type"] is FlowResultType.CREATE_ENTRY, result
    assert lv.called and st.call_args.args == (VIN,)
    assert result["data"][CONF_ACCOUNT]["tokens"]["refresh_token"] == "RT1"


async def test_token_transfer_kicked_jwt_and_errors(hass):
    with patch(f"{CLIENT}.list_vehicles", side_effect=ZeekrAuthError("401", "kicked")), \
         patch(f"{CLIENT}.get_status", side_effect=ZeekrAuthError("401", "dead")):
        result = await _menu(hass, "tokens")
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"tokens_json": "[1]"})
        assert result["errors"] == {"base": "invalid_json"}
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"tokens_json": json.dumps({"tokens": {}})})
        assert result["errors"] == {"base": "no_tokens"}
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"tokens_json": json.dumps(account_data())})
        assert result["errors"] == {"base": "invalid_auth"}
    # kicked jwt is fine as long as the access/refresh tokens read the status
    with patch(f"{CLIENT}.list_vehicles", side_effect=ZeekrAuthError("401", "kicked")), \
         patch(f"{CLIENT}.get_status", return_value={}):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"tokens_json": json.dumps(account_data())})
        result = await _name(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ACCOUNT]["vehicles"][0]["plate_no"] == "A12345"


async def test_account_with_several_cars(hass):
    """One entry per account; pick cars, name each; duplicate defaults get the plate."""
    cars = [CAR, VehicleRef(vin="LVVDB21B8MD999999", model="DC1E-A2", plate_no="B1"),
            VehicleRef(vin="LVVDB21B8MD777777", model="ZZ9E", nick_name="Мишка")]

    async def authenticate(self, code):
        self.account.vehicles = list(cars)
        return list(cars)

    async def login(hass):
        result = await _menu(hass, "sms")
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"mobile": "13800000000", "region_code": "+86"})
        return await hass.config_entries.flow.async_configure(result["flow_id"],
                                                              {"sms_code": "1"})

    with patch(f"{CLIENT}.send_sms"), patch(f"{CLIENT}.authenticate", authenticate):
        result = await login(hass)
        assert result["step_id"] == "vehicles"
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"vins": []})
        assert result["errors"] == {"base": "no_vehicle_selected"}
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"vins": [c.vin for c in cars]})
        defaults = []
        for _ in cars:
            assert result["step_id"] == "name"
            defaults.append(result["data_schema"]({})["name"])
            result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        assert defaults == ["Zeekr 001 A12345", "Zeekr 001 B1", "Мишка"]
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert list(result["data"][CONF_VEHICLES]) == [c.vin for c in cars]
        # the same account again -> already configured (before any naming)
        result = await login(hass)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"


async def test_unknown_model_defaults_to_zeekr(hass):
    async def authenticate(self, code):
        car = VehicleRef(vin=VIN, model="QQ1E-A1")
        self.account.vehicles = [car]
        return [car]

    with patch(f"{CLIENT}.send_sms"), patch(f"{CLIENT}.authenticate", authenticate):
        result = await _menu(hass, "sms")
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"mobile": "13800000000", "region_code": "+86"})
        result = await hass.config_entries.flow.async_configure(result["flow_id"],
                                                                {"sms_code": "1"})
    assert result["data_schema"]({})["name"] == "Zeekr"


async def test_reauth_sms_keeps_device_id(hass, entry):
    seen = {}

    async def authenticate(self, code):
        seen["device"] = self.account.device.device_id
        self.account.tokens.access_token, self.account.tokens.refresh_token = "AT9", "RT9"
        self.account.vehicles = [CAR]
        return [CAR]

    with patch(f"{CLIENT}.send_sms"), patch(f"{CLIENT}.authenticate", authenticate):
        result = await entry.start_reauth_flow(hass)
        assert result["type"] is FlowResultType.MENU
        result = await _menu(hass, "sms", flow_id=result["flow_id"])
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"mobile": "13800000000", "region_code": "+86"})
        result = await hass.config_entries.flow.async_configure(result["flow_id"],
                                                                {"sms_code": "1"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reauth_successful"
    assert seen["device"] == "DEV1"
    assert entry.data[CONF_ACCOUNT]["tokens"]["refresh_token"] == "RT9"
    assert entry.data[CONF_VEHICLES] == {VIN: {"name": "Zeekr 001"}}   # names kept


async def test_reauth_other_account_aborts(hass, entry):
    other = VehicleRef(vin="LVVDB21B8MD999999")
    with patch(f"{CLIENT}.send_sms"), \
         patch(f"{CLIENT}.authenticate", return_value=[other]):
        result = await entry.start_reauth_flow(hass)
        result = await _menu(hass, "sms", flow_id=result["flow_id"])
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"mobile": "13900000000", "region_code": "+86"})
        result = await hass.config_entries.flow.async_configure(result["flow_id"],
                                                                {"sms_code": "1"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "wrong_account"


async def test_options_research(hass, entry):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "research"})
    result = await hass.config_entries.options.async_configure(result["flow_id"],
                                                               {"research": "off"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {"research": "off"}
