"""Config flow: SMS login (legacy scheme) or transfer of existing tokens; reauth; options.

SMS path = ``tools/login.py legacy-sms`` + ``legacy-login`` of zeekr-cloud:
SMS code -> gateway jwt -> new-API login -> vehicle-list. The phone number is
kept in the entry (for reauth) and never logged.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .account import account_from_data, account_key, account_to_data, default_name, vehicle
from .api import Account, DeviceInfo, LegacyZeekrClient, VehicleRef
from .api.errors import ZeekrApiError, ZeekrAuthError, ZeekrError, ZeekrHttpError
from .const import (
    CONF_ACCOUNT,
    CONF_MOBILE,
    CONF_NAME,
    CONF_REGION,
    CONF_RESEARCH,
    CONF_SMS_CODE,
    CONF_TOKENS_JSON,
    CONF_VEHICLES,
    CONF_VINS,
    DEFAULT_NAME,
    DEFAULT_REGION,
    DEFAULT_RESEARCH,
    DOMAIN,
    MODEL_NAMES,
    RESEARCH_MODES,
)

_LOGGER = logging.getLogger(__name__)


def _normalize_mobile(raw: str, region: str) -> str:
    digits = "".join(ch for ch in raw if ch.isdigit())
    prefix = "".join(ch for ch in region if ch.isdigit())
    if prefix and digits.startswith(prefix) and len(digits) > 11:
        digits = digits[len(prefix):]
    return digits


class ZeekrConfigFlow(ConfigFlow, domain=DOMAIN):
    """Login -> pick the cars -> name each -> one entry per account."""

    VERSION = 1

    def __init__(self) -> None:
        self._account: Account | None = None
        self._client: LegacyZeekrClient | None = None
        self._vehicles: list[VehicleRef] = []
        self._queue: list[str] = []          # VINs still waiting for a name
        self._names: dict[str, str] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> ZeekrOptionsFlow:
        return ZeekrOptionsFlow()

    # --- entry points ---------------------------------------------------------
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="user", menu_options=["sms", "tokens"])

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(step_id="reauth_confirm", menu_options=["sms", "tokens"])

    def _previous_account(self) -> Account | None:
        if self.source != SOURCE_REAUTH:
            return None
        return account_from_data(self._get_reauth_entry().data.get(CONF_ACCOUNT) or {})

    def _new_client(self, account: Account) -> LegacyZeekrClient:
        self._account = account
        self._client = LegacyZeekrClient(account, async_get_clientsession(self.hass))
        return self._client

    # --- SMS login --------------------------------------------------------------
    async def async_step_sms(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        prev = self._previous_account()
        if user_input is not None:
            region = user_input.get(CONF_REGION) or DEFAULT_REGION
            mobile = _normalize_mobile(user_input[CONF_MOBILE], region)
            if len(mobile) < 6:
                errors[CONF_MOBILE] = "invalid_mobile"
            else:
                # Keep the device id across reauth: the cloud sees the same "phone".
                device_id = (prev.device.device_id if prev and prev.device.device_id
                             else uuid.uuid4().hex.upper())
                client = self._new_client(Account(
                    mobile=mobile, device=DeviceInfo(device_id=device_id, region_code=region)))
                try:
                    await client.send_sms()
                except ZeekrHttpError:
                    errors["base"] = "cannot_connect"
                except ZeekrApiError as err:
                    _LOGGER.debug("SMS request refused: %s", err)
                    errors["base"] = "sms_failed"
                else:
                    return await self.async_step_code()
        schema = vol.Schema({
            vol.Required(CONF_MOBILE, default=prev.mobile if prev else ""): TextSelector(
                TextSelectorConfig(type=TextSelectorType.TEL)),
            vol.Required(CONF_REGION, default=(prev.device.region_code if prev
                                               else DEFAULT_REGION)): str,
        })
        return self.async_show_form(step_id="sms", data_schema=schema, errors=errors)

    async def async_step_code(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and self._client is not None:
            try:
                vehicles = await self._client.authenticate(user_input[CONF_SMS_CODE].strip())
            except ZeekrHttpError:
                errors["base"] = "cannot_connect"
            except ZeekrError as err:
                _LOGGER.debug("SMS login failed: %s", err)
                errors["base"] = "invalid_code"
            else:
                return await self._vehicles_found(vehicles)
        return self.async_show_form(
            step_id="code", errors=errors,
            data_schema=vol.Schema({vol.Required(CONF_SMS_CODE): str}))

    # --- token transfer (account.json from zeekr-rec) ---------------------------
    async def async_step_tokens(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                raw = json.loads(user_input[CONF_TOKENS_JSON])
                if not isinstance(raw, dict):
                    raise ValueError("not an object")
                account = account_from_data(raw)
            except (ValueError, TypeError):
                errors["base"] = "invalid_json"
            else:
                if not (account.tokens.access_token and account.tokens.refresh_token):
                    errors["base"] = "no_tokens"
                else:
                    if not account.device.device_id:
                        account.device.device_id = uuid.uuid4().hex.upper()
                    errors = await self._check_tokens(self._new_client(account))
                    if not errors:
                        return await self._vehicles_found(account.vehicles)
        return self.async_show_form(
            step_id="tokens", errors=errors,
            data_schema=vol.Schema({vol.Required(CONF_TOKENS_JSON): TextSelector(
                TextSelectorConfig(multiline=True))}))

    async def _check_tokens(self, client: LegacyZeekrClient) -> dict[str, str]:
        """Prove the tokens work with one status read (refreshes on 401 by itself)."""
        account = client.account
        if client.account.tokens.jwt_token:
            # Best effort: vehicle-list gives model/plate/OS, but needs the gateway
            # jwt, which the phone may have kicked already (that is not an error).
            known = {v.vin: v for v in account.vehicles}
            try:
                listed = await client.list_vehicles()
            except ZeekrError as err:
                _LOGGER.debug("vehicle-list with transferred jwt failed: %s", err)
                account.vehicles = list(known.values())
            else:
                account.vehicles = listed or list(known.values())
        if not account.vehicles:
            return {"base": "no_vehicles"}
        try:
            await client.get_status(account.vehicles[0].vin)
        except ZeekrAuthError:
            return {"base": "invalid_auth"}
        except ZeekrHttpError:
            return {"base": "cannot_connect"}
        except ZeekrError as err:
            _LOGGER.debug("status read with transferred tokens failed: %s", err)
            return {"base": "invalid_auth"}
        return {}

    # --- vehicles and entry --------------------------------------------------------
    async def _vehicles_found(self, vehicles: list[VehicleRef]) -> ConfigFlowResult:
        """One entry per account: every chosen car of it, one shared session."""
        assert self._account is not None
        self._vehicles = list(vehicles)
        if not self._vehicles:
            return self.async_abort(reason="no_vehicles")
        await self.async_set_unique_id(account_key(self._account))
        if self.source == SOURCE_REAUTH:
            entry = self._get_reauth_entry()
            configured = set(entry.data.get(CONF_VEHICLES, {}))
            if not configured <= {v.vin for v in self._vehicles}:
                return self.async_abort(reason="wrong_account")
            # same cars -> same account even if the key source changed (no phone in json)
            await self.async_set_unique_id(entry.unique_id)
            return self.async_update_reload_and_abort(
                entry, data_updates={CONF_ACCOUNT: account_to_data(self._account)})
        self._abort_if_unique_id_configured()
        if len(self._vehicles) == 1:
            self._queue = [self._vehicles[0].vin]
            return await self.async_step_name()
        return await self.async_step_vehicles()

    async def async_step_vehicles(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            chosen = [v.vin for v in self._vehicles if v.vin in user_input[CONF_VINS]]
            if chosen:
                self._queue = chosen
                return await self.async_step_name()
            errors["base"] = "no_vehicle_selected"
        options = [SelectOptionDict(value=v.vin, label=self._label(v)) for v in self._vehicles]
        return self.async_show_form(step_id="vehicles", errors=errors, data_schema=vol.Schema({
            vol.Required(CONF_VINS, default=[v.vin for v in self._vehicles]): SelectSelector(
                SelectSelectorConfig(options=options, multiple=True,
                                     mode=SelectSelectorMode.LIST))}))

    @staticmethod
    def _label(ref: VehicleRef) -> str:
        parts = [default_name(ref, MODEL_NAMES, DEFAULT_NAME), ref.plate_no, f"…{ref.vin[-4:]}"]
        return " · ".join(p for p in parts if p)

    def _suggest(self, ref: VehicleRef) -> str:
        """Default name; made unique among this account's cars (plate, else VIN tail)."""
        name = default_name(ref, MODEL_NAMES, DEFAULT_NAME)
        same = [v for v in self._vehicles if v.vin in self._queue + list(self._names)
                and default_name(v, MODEL_NAMES, DEFAULT_NAME) == name]
        if len(same) > 1:
            name = f"{name} {ref.plate_no or ref.vin[-4:]}"
        return name

    async def async_step_name(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Device name, one car at a time. HA derives entity_ids from it once."""
        assert self._account is not None
        vin = self._queue[0]
        ref = vehicle(self._account, vin)
        if user_input is not None:
            self._names[vin] = user_input[CONF_NAME].strip() or self._suggest(ref)
            self._queue.pop(0)
            if self._queue:
                return await self.async_step_name()
            return self._create()
        return self.async_show_form(
            step_id="name",
            data_schema=vol.Schema({vol.Required(CONF_NAME, default=self._suggest(ref)): str}),
            description_placeholders={"plate": ref.plate_no or "—", "model": ref.model or "—",
                                      "vin": f"…{vin[-4:]}"})

    def _create(self) -> ConfigFlowResult:
        assert self._account is not None
        data = {CONF_ACCOUNT: account_to_data(self._account),
                CONF_VEHICLES: {vin: {CONF_NAME: name} for vin, name in self._names.items()}}
        return self.async_create_entry(title=", ".join(self._names.values()), data=data,
                                       options={CONF_RESEARCH: DEFAULT_RESEARCH})


class ZeekrOptionsFlow(OptionsFlowWithReload):
    """Research mode: off / record / record + raw services."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        current = self.config_entry.options.get(CONF_RESEARCH, DEFAULT_RESEARCH)
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            vol.Required(CONF_RESEARCH, default=current): SelectSelector(SelectSelectorConfig(
                options=list(RESEARCH_MODES), translation_key=CONF_RESEARCH,
                mode=SelectSelectorMode.LIST))}))
