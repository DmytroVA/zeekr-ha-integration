"""Legacy (1.9.x-scheme) live client — the working path that needs no secrets.

The official 5.0.8 app no longer uses these endpoints, but the server still
honours them: the 1.9.x Home Assistant integration polls the live car through
exactly this chain. We keep it as the working live path until the 5.0.8
white-box signing secrets are captured (see docs/auth.md).

Chain: SMS -> mobile login (jwt) -> accessCodeList (YIKAT_NEW) -> legacy account
session -> new-API login (access/refresh) -> vehicle-list / status. No clientId,
no white-box secret; all keys are the known constants in const.LEGACY_*.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any, List, Mapping, Optional

import aiohttp

from . import const, signing
from .errors import ZeekrApiError, ZeekrAuthError, ZeekrHttpError, raise_for_code
from .session import Account, VehicleRef, jwt_exp


_TOKEN_CODES = {const.NET_CODE_TOKEN_FAILED, const.NET_CODE_TOKEN_EXPIRE,
                const.NET_CODE_TOKEN_KICK, const.NET_CODE_TOKEN_OFF}


def _now_ms() -> str:
    return str(int(time.time() * 1000))


def _url(base: str, path: str, params: Optional[Mapping[str, Any]]) -> str:
    if not params:
        return base + path
    from urllib.parse import quote, urlencode
    return f"{base}{path}?{urlencode(params, doseq=True, quote_via=quote, safe='~')}"


class LegacyZeekrClient:
    """Reproduces the 1.9.x login + read path (live-verifiable, no secrets)."""

    def __init__(self, account: Account, session: aiohttp.ClientSession,
                 on_update=None, debug: bool = False) -> None:
        self.account = account
        self._session = session
        self._on_update = on_update   # called after each token change (persist)
        self.debug = debug
        # One refresh at a time: the refresh token rotates, so a second concurrent
        # refresh with the old one would fail and lose the session (several cars,
        # several pollers, one account).
        self._refresh_lock = asyncio.Lock()

    def _persist(self) -> None:
        if self._on_update is not None:
            self._on_update()

    # --- transport ---------------------------------------------------------
    async def _send(self, base, method, path, params=None, payload=None, headers=None):
        url = _url(base, path, params)
        # Send the exact compact bytes that were signed (aiohttp's json= adds
        # spaces, which breaks the body-MD5 the server recomputes). See docs.
        import json as _json
        data = (
            _json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if payload is not None else None
        )
        try:
            async with self._session.request(
                method, url, data=data, headers=dict(headers or {}),
                timeout=aiohttp.ClientTimeout(total=25),
            ) as r:
                if r.status in (401, 403):
                    raise ZeekrAuthError(str(r.status), f"HTTP {r.status}", path)
                text = await r.text()
        except aiohttp.ClientError as exc:
            raise ZeekrHttpError(f"{method} {url}: {exc}") from exc
        import json as _json
        try:
            data = _json.loads(text) if text else {}
        except ValueError as exc:
            raise ZeekrHttpError(f"{url}: non-JSON: {text[:200]}") from exc
        return data

    @staticmethod
    def _expect(data: dict, code: str, path: str) -> dict:
        got = str(data.get("code"))
        if got != code:
            raise_for_code(got, data.get("msg") or data.get("message") or "", path)
            raise ZeekrApiError(got, data.get("msg") or "unexpected code", path)
        return data

    # --- gateway headers (legacy) -----------------------------------------
    def _gateway_headers(self) -> dict:
        ts = _now_ms()
        nonce = str(int(time.time() * 1000) % 100000000)
        dev = self.account.device
        headers = {
            "request-original": "zeekr-app",
            "Accept-Language": "zh-Hans-CN;q=1, en-CN;q=0.9",
            "Content-Type": "application/json",
            "x_ca_secret": const.GATEWAY_MSE_TOKEN,
            "Accept": "*/*",
            "riskToken": const.LEGACY_RISK_TOKEN,
            "Version": "2",
            "WorkspaceId": "prod",
            "x_ca_key": const.GATEWAY_CA_KEY,
            "app_type": "IOS",
            "app_version": "4.0.2",
            "phone_model": "iPhone13",
            "phone_version": "17.4.1",
            "x_gray_code": "gray74",
            "x_ca_timestamp": ts,
            "x_ca_nonce": nonce,
            "x_ca_sign": signing.gateway_sign(const.GATEWAY_MSE_TOKEN, ts, nonce),
            "app_code": "toc_ios_zeekrapp",
            "device_id": dev.device_id,
        }
        if self.account.tokens.jwt_token:
            headers["Authorization"] = self.account.tokens.jwt_token
        return headers

    def _legacy_account_headers(self, method, path, params, payload) -> dict:
        ts = _now_ms()
        nonce = str(uuid.uuid4()).upper()
        headers = {
            "content-type": "application/json",
            "x-api-signature-version": "1.0",
            "x-app-id": "ZEEKRAPP",
            "x-device-model": "iPhone",
            "x-device-manufacture": "Apple",
            "x-agent-type": "iOS",
            "x-device-type": "mobile",
            "platform": "NON-CMA",
            "x-env-type": "production",
            "accept-language": "zh-Hans-CN;q=1, en-CN;q=0.9",
            "x-agent-version": "17.4.1",
            "accept": "application/json;responseformat=3",
            "x-device-brand": "Apple",
            "x-operator-code": "ZEEKR",
            "x-device-identifier": self.account.device.device_id,
            "authorization": self.account.tokens.legacy_access_token,
            "x-client-id": self.account.tokens.client_id,
            "x-timestamp": ts,
            "x-api-signature-nonce": nonce,
        }
        headers["x-signature"] = signing.legacy_account_signature(
            method, path, params, payload, ts, nonce, const.LEGACY_ACCOUNT_SECRET
        )
        return headers

    def _new_headers(self, method, path, params, payload, extra=None,
                     host: str = const.HOST_LEGACY_NEW) -> dict:
        ts = _now_ms()
        nonce = str(uuid.uuid4()).upper()
        headers = {
            "X-APP-ID": const.LEGACY_NEW_SIGNING_ID,
            "X-TIMESTAMP": ts,
            "X-API-SIGNATURE-VERSION": "2.0",
            "Accept-Language": "zh-CN",
            "Content-Type": "application/json;charset=UTF-8",
            "X-PROJECT-ID": "ZEEKR",
            "X-P": "iOS",
            "X-DEVICE-ID": self.account.device.device_id,
            "X-APP-OS-VERSION": "4.9.9",
            "X-PLATFORM": "APP",
            "X-API-SIGNATURE-NONCE": nonce,
            "Authorization": self.account.tokens.access_token,
        }
        headers.update(extra or {})
        # Encrypt X-VIN if present (AES-CBC, known legacy keys).
        if headers.get("X-VIN"):
            headers["X-VIN"] = signing.encrypt_vin(
                headers["X-VIN"], const.LEGACY_VIN_KEY, const.LEGACY_VIN_IV
            )
        import json as _json
        body = _json.dumps(payload, ensure_ascii=False, separators=(",", ":")) if payload is not None else None
        url = _url(host, path, params)
        if self.debug:
            print(f"--- new_headers {method} {path} ---")
            print("headers:", {k: (v[:12] + "…" if k.lower() == "authorization" and v else v)
                               for k, v in headers.items()})
            print("canonical:", repr(signing.build_canonical_string(
                method, url, headers, body, body_is_json=payload is not None,
                signed_headers=const.LEGACY_SIGNED_HEADERS)))
        headers[const.TSP_SIGNATURE_HEADER] = signing.tsp_signature(
            const.LEGACY_NEW_SECRET, method, url, headers, body,
            body_is_json=payload is not None, signed_headers=const.LEGACY_SIGNED_HEADERS,
        )
        return headers

    # --- flow --------------------------------------------------------------
    async def send_sms(self) -> None:
        """Request an SMS login code (number sent in plain, as the old app did)."""
        data = await self._send(
            const.HOST_GATEWAY, "GET", const.PATH_LEGACY_SMS,
            params={"mobile": self.account.mobile, "x_ca_time": _now_ms(),
                    "regionCode": self.account.device.region_code},
            headers=self._gateway_headers(),
        )
        self._expect(data, const.NET_CODE_SUCCESS, const.PATH_LEGACY_SMS)

    async def mobile_login(self, sms_code: str) -> None:
        """Step 1: SMS code -> gateway jwtToken. Persists immediately."""
        dev = self.account.device
        login = await self._send(
            const.HOST_GATEWAY, "POST", const.PATH_LEGACY_LOGIN,
            payload={"mobile": self.account.mobile, "deviceId": dev.device_id,
                     "smsCode": sms_code, "channel": 2, "x_ca_time": _now_ms(),
                     "deviceName": "iPhone13", "skipSmsCode": "0",
                     "regionCode": dev.region_code, "ip": "192.168.1.1"},
            headers=self._gateway_headers(),
        )
        self._expect(login, const.NET_CODE_SUCCESS, const.PATH_LEGACY_LOGIN)
        self.account.tokens.jwt_token = (login.get("data") or {}).get("jwtToken", "")
        if not self.account.tokens.jwt_token:
            raise ZeekrAuthError(login.get("code"), "no jwtToken", const.PATH_LEGACY_LOGIN)
        self._persist()

    async def fetch_access_code(self) -> str:
        """Step 2: accessCodeList -> YIKAT_NEW (repeatable with the stored jwt)."""
        codes = await self._send(
            const.HOST_GATEWAY, "GET", const.PATH_LEGACY_ACCESS_CODE_LIST,
            params={"envType": 3}, headers=self._gateway_headers(),
        )
        self._expect(codes, const.NET_CODE_SUCCESS, const.PATH_LEGACY_ACCESS_CODE_LIST)
        auth_code = (codes.get("data") or {}).get("YIKAT_NEW")
        if not auth_code:
            raise ZeekrApiError(codes.get("code"), "no YIKAT_NEW",
                                const.PATH_LEGACY_ACCESS_CODE_LIST)
        return str(auth_code)

    async def account_session(self, auth_code: str) -> None:
        """Step 3: legacy account session (HMAC-SHA1). Stores legacy tokens."""
        params = {"identity_type": "zeekr"}
        payload = {"authCode": auth_code}
        if self.debug:
            ts, nonce = _now_ms(), "DEBUG-NONCE"
            print("--- account_session canonical ---")
            print(repr(signing.legacy_account_canonical(
                "POST", const.PATH_LEGACY_SESSION, params, payload, ts, nonce)))
        session = await self._send(
            const.HOST_LEGACY_ACCOUNT, "POST", const.PATH_LEGACY_SESSION,
            params=params, payload=payload,
            headers=self._legacy_account_headers(
                "POST", const.PATH_LEGACY_SESSION, params, payload),
        )
        if self.debug:
            print("--- account_session response ---")
            print(session)
        self._expect(session, "1000", const.PATH_LEGACY_SESSION)
        sdata = session.get("data") or {}
        self.account.tokens.legacy_access_token = str(sdata.get("accessToken", ""))
        self.account.tokens.legacy_refresh_token = str(sdata.get("refreshToken", ""))
        self.account.tokens.client_id = str(sdata.get("clientId", ""))
        if sdata.get("userId"):
            self.account.tokens.user_id = str(sdata["userId"])
        self._persist()

    async def new_login(self) -> None:
        """Step 4: new-API login (HMAC-SHA256) -> access/refresh token."""
        dev = self.account.device
        payload = {"loginDeviceType": 1, "identityType": 5, "loginSystem": "ios",
                   "loginDeviceId": dev.device_id, "token": self.account.tokens.jwt_token,
                   "loginPhoneBrand": "Apple"}
        new_login = await self._send(
            const.HOST_LEGACY_NEW, "POST", const.PATH_LEGACY_NEW_LOGIN, payload=payload,
            headers=self._new_headers(
                "POST", const.PATH_LEGACY_NEW_LOGIN, None, payload,
                extra={"Authorization": self.account.tokens.jwt_token}),
        )
        if self.debug:
            print("--- new_login response ---", new_login)
        self._expect(new_login, const.NET_CODE_SUCCESS, const.PATH_LEGACY_NEW_LOGIN)
        self._store_new_tokens(new_login.get("data") or {}, const.PATH_LEGACY_NEW_LOGIN)
        self._persist()

    async def resume(self) -> List[VehicleRef]:
        """Minimal path from the stored jwt: new-API login -> vehicle list.

        The gateway jwt is exchanged for a new-API session directly; the legacy
        account session (accessCodeList -> /auth/account/session/secure) is only
        needed to enumerate old-model cars for exclusion, which we don't need.
        Call ``account_session_chain`` if a flow turns out to require it.
        """
        await self.new_login()
        return await self.list_vehicles()

    async def account_session_chain(self) -> None:
        """Optional legacy account binding (accessCodeList -> account session)."""
        auth_code = await self.fetch_access_code()
        await self.account_session(auth_code)

    async def authenticate(self, sms_code: str) -> List[VehicleRef]:
        """Full chain: SMS login then resume(); stores tokens; returns vehicles."""
        await self.mobile_login(sms_code)
        return await self.resume()

    async def list_vehicles(self) -> List[VehicleRef]:
        data = await self._send(
            const.HOST_LEGACY_NEW, "GET", const.PATH_LEGACY_VEHICLE_LIST,
            params={"needSharedCar": "true"},
            headers=self._new_headers(
                "GET", const.PATH_LEGACY_VEHICLE_LIST, {"needSharedCar": "true"}, None,
                extra={"Authorization": self.account.tokens.jwt_token}),
        )
        self._expect(data, const.NET_CODE_SUCCESS, const.PATH_LEGACY_VEHICLE_LIST)
        rows = data.get("data") or []
        vehicles = [
            VehicleRef(vin=str(r["vin"]), model=str(r.get("appModelCode") or ""),
                       plate_no=str(r.get("plateNo") or ""),
                       os_version=str(r.get("displayOSVersion") or ""),
                       nick_name=str(r.get("nickName") or ""))
            for r in rows if isinstance(r, dict) and r.get("vin")
        ]
        self.account.vehicles = vehicles
        self._persist()
        return vehicles

    async def tsp_request(self, method: str, path: str, params=None, payload=None,
                          vin: Optional[str] = None, extra=None,
                          host: str = const.HOST_LEGACY_NEW,
                          auto_refresh: bool = True) -> dict:
        """Signed new-API call; returns the raw response envelope (no code check).

        With ``vin`` the call is a vehicle call: ``X-VIN`` (encrypted) and the
        vehicle ``X-APP-ID``, exactly as the working status request. Used by
        ``tools/probe.py`` (R4) to try any 5.0.8 path on the legacy host.
        """
        hdr = dict(extra or {})
        if vin:
            hdr.setdefault("X-VIN", vin)
            hdr.setdefault("X-APP-ID", const.LEGACY_NEW_APP_ID)

        async def call() -> dict:
            return await self._send(
                host, method, path, params=params, payload=payload,
                headers=self._new_headers(method, path, params, payload, extra=hdr, host=host),
            )

        # An expired/replaced access token answers HTTP 401 (or a token code in
        # the envelope). Refresh once and retry; the refresh works even when the
        # gateway jwt was kicked (R6). Explicit Authorization overrides skip it.
        if not auto_refresh or "Authorization" in hdr:
            return await call()
        used = self.account.tokens.access_token
        try:
            data = await call()
        except ZeekrAuthError:
            data = None
        if data is not None and str(data.get("code")) not in _TOKEN_CODES:
            return data
        await self.refresh(rejected=used)
        return await call()

    async def gateway_request(self, method: str, path: str, params=None,
                              payload=None) -> dict:
        """Gateway (api-gw-toc) call with the stored jwt; raw envelope."""
        return await self._send(const.HOST_GATEWAY, method, path, params=params,
                                payload=payload, headers=self._gateway_headers())

    async def get_status(self, vin: str) -> dict:
        """Fetch the latest v2.0 status document for one VIN."""
        data = await self.tsp_request(
            "GET", const.PATH_LEGACY_STATUS,
            params={"latest": "false", "target": "new"}, vin=vin)
        self._expect(data, const.NET_CODE_SUCCESS, const.PATH_LEGACY_STATUS)
        return data.get("data") or {}

    async def refresh(self, rejected: Optional[str] = None) -> None:
        """Refresh the token pair.

        ``rejected`` = the access token a call was refused with (401). If another
        caller has already replaced it, there is nothing to do: refreshing again
        would spend the rotated refresh token for nothing.
        """
        async with self._refresh_lock:
            if rejected is not None and self.account.tokens.access_token != rejected:
                return
            await self._refresh()

    async def _refresh(self) -> None:
        t = self.account.tokens
        if not t.refresh_token or not t.access_token:
            raise ZeekrAuthError(None, "cannot refresh without tokens", const.PATH_LEGACY_NEW_REFRESH)
        payload = {"loginDeviceType": 1, "loginDeviceId": self.account.device.device_id,
                   "loginPhoneBrand": "Apple", "loginSystem": "ios",
                   "refreshToken": t.refresh_token, "accessToken": t.access_token}
        data = await self._send(
            const.HOST_LEGACY_NEW, "POST", const.PATH_LEGACY_NEW_REFRESH, payload=payload,
            headers=self._new_headers(
                "POST", const.PATH_LEGACY_NEW_REFRESH, None, payload,
                extra={"Authorization": t.jwt_token}),
        )
        self._expect(data, const.NET_CODE_SUCCESS, const.PATH_LEGACY_NEW_REFRESH)
        self._store_new_tokens(data.get("data") or {}, const.PATH_LEGACY_NEW_REFRESH)
        # The old access token is dead (HTTP 401) the moment this succeeds, and
        # the refresh token rotates: persist now or the session is lost (R6).
        self._persist()

    def access_ttl(self) -> Optional[float]:
        """Seconds until the access token expires (None if unknown)."""
        exp = jwt_exp(self.account.tokens.access_token)
        return None if exp is None else exp - time.time()

    async def ensure_fresh(self, min_ttl: float = 86_400) -> bool:
        """Refresh if the access token expires within ``min_ttl`` s. True if refreshed."""
        ttl = self.access_ttl()
        if ttl is not None and ttl > min_ttl:
            return False
        before = self.account.tokens.access_token
        await self.refresh(rejected=before)
        return self.account.tokens.access_token != before

    def _store_new_tokens(self, data: dict, path: str) -> None:
        access = data.get("accessToken")
        if not access:
            raise ZeekrAuthError(None, "no accessToken in response", path)
        self.account.tokens.access_token = str(access)
        if data.get("refreshToken"):
            self.account.tokens.refresh_token = str(data["refreshToken"])
        for key, attr in (("expiresIn", "expires_in"), ("refreshExpiresIn", "refresh_expires_in")):
            if data.get(key) is not None:
                try:
                    setattr(self.account.tokens, attr, int(data[key]))
                except (TypeError, ValueError):
                    pass
