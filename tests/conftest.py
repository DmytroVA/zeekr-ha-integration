"""Shared fixtures: a fake cloud behind LegacyZeekrClient (no network)."""

from __future__ import annotations

import base64
import json
import time
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.zeekr_cloud.const import (
    CONF_ACCOUNT,
    CONF_NAME,
    CONF_VEHICLES,
    CONF_RESEARCH,
    DOMAIN,
    ENDPOINTS,
    PATH_BOOKING_SET,
    PATH_CHARGE_CONTROL,
    PATH_CONTROL,
    PATH_CONTROL_RESULT,
    RESEARCH_RECORD,
)

VIN = "LVVDB21B8MD123456"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def fast_commands():
    """No real 2 s / 1.5 s waits in the command queue."""
    with patch("custom_components.zeekr_cloud.commands.COMMAND_POLL_EVERY", 0.01), \
         patch("custom_components.zeekr_cloud.commands.ZAF_BATCH_WINDOW", 0.05):
        yield


@pytest.fixture(autouse=True)
def captures_in_tmp(hass, tmp_path):
    """Research files go to a per-test config dir, not the shared testing_config."""
    hass.config.config_dir = str(tmp_path)
    yield


def jwt(exp: float) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"exp": int(exp)}).encode()).decode().rstrip("=")
    return f"h.{body}.s"


def status_doc(*, power_mode="0", age_s=30, charger_conn="0", v2l_conn="0") -> dict:
    return {
        "updateTime": int((time.time() - age_s) * 1000),
        "basic": {"position": {"latitude": "30.1", "longitude": "120.2", "posCanBeTrusted": "true"}},
        "temStatus": {"powerMode": power_mode},
        "electricVehicleStatus": {"chargeLevel": "74", "statusOfChargerConnection": charger_conn,
                                  "disChargeConnectStatus": v2l_conn},
    }


def account_data(access_exp: float | None = None) -> dict:
    exp = access_exp if access_exp is not None else time.time() + 5 * 86400
    return {
        "mobile": "13800000000",
        "device": {"device_id": "DEV1", "region_code": "+86"},
        "tokens": {"jwt_token": "JWT", "access_token": jwt(exp), "refresh_token": "RT1"},
        "vehicles": [{"vin": VIN, "model": "DC1E-A2", "plate_no": "A12345", "os_version": "7.2.5e"}],
    }


class FakeCloud:
    """Answers tsp_request by endpoint name; records the calls."""

    def __init__(self) -> None:
        self.status = status_doc()
        self.replies: dict[str, Any] = {
            "qrvs": {"chargerState": "2", "chargePower": "7.0"},
            "soc": {"soc": "900"},
            "dsoc": {"soc": "0"},
            "booking": {"priorityToSoc": False, "settings": [
                {"id": 1, "sts": 0, "startTime": "22:00:00", "endTime": "06:00:00"},
                {"id": 2, "sts": 0, "startTime": "22:00:00", "endTime": "06:00:00"}]},
        }
        self.calls: list[str] = []
        self.fail: Exception | None = None
        self.codes: dict[str, str] = {}
        self._by_path = {path: name for name, (_m, path, _p) in ENDPOINTS.items()}
        # commands: every POST -> (path, body); verdicts popped per command (default "1")
        self.posts: list[tuple[str, dict]] = []
        self.verdicts: list[str] = []
        self.post_code = "000000"
        self._verdict: dict[str, str] = {}

    async def tsp_request(self, method, path, params=None, payload=None, vin=None, **kw):
        if path in (PATH_CONTROL, PATH_CHARGE_CONTROL, PATH_BOOKING_SET):
            self.posts.append((path, payload))
            self.calls.append("command")
            sid = str(len(self.posts))
            self._verdict[sid] = self.verdicts.pop(0) if self.verdicts else "1"
            if self.post_code != "000000":
                return {"code": self.post_code, "msg": "refused", "data": None}
            return {"code": "000000", "msg": "ok", "data": {"sessionId": sid}}
        if path == PATH_CONTROL_RESULT:
            return {"code": "000000", "data": {"status": self._verdict[params["sessionId"]]}}
        name = self._by_path[path]
        self.calls.append(name)
        if self.fail is not None:
            raise self.fail
        data = self.status if name == "status" else self.replies[name]
        return {"code": self.codes.get(name, "000000"), "msg": "x", "data": data}


@pytest.fixture
def cloud():
    fake = FakeCloud()

    async def tsp_request(self, *args, **kwargs):
        return await fake.tsp_request(*args, **kwargs)

    async def ensure_fresh(self, min_ttl=86400):
        return False

    with patch("custom_components.zeekr_cloud.api.legacy.LegacyZeekrClient.tsp_request",
               tsp_request), \
         patch("custom_components.zeekr_cloud.api.legacy.LegacyZeekrClient.ensure_fresh",
               ensure_fresh):
        yield fake


@pytest.fixture
def entry(hass) -> MockConfigEntry:
    from custom_components.zeekr_cloud.account import account_from_data, account_key
    e = MockConfigEntry(domain=DOMAIN, unique_id=account_key(account_from_data(account_data())),
                        title="Zeekr 001",
                        data={CONF_ACCOUNT: account_data(),
                              CONF_VEHICLES: {VIN: {CONF_NAME: "Zeekr 001"}}},
                        options={CONF_RESEARCH: RESEARCH_RECORD})
    e.add_to_hass(hass)
    return e
