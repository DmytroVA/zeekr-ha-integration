"""Credential, secret, and token containers with ``.secrets/`` persistence.

Nothing here is ever logged or written outside ``.secrets/`` (git-ignored).
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List, Optional

from . import const

# Repo-root/.secrets (two levels up from this file: zeekr_cloud/session.py).
SECRETS_DIR = Path(__file__).resolve().parent.parent / ".secrets"


@dataclass
class SigningSecrets:
    """Static per-app signing material (same for every user; extracted once).

    The 5.0.8 values are white-box encrypted in the app (iwall); until they are
    captured from a running app they are empty and TSP calls will fail. The
    ``legacy_*`` values are the old 1.9.x integration's proven-working keys for
    the ``snc-tsp-api.zeekrlife.com`` scheme (verified: that integration polls
    the live car). They are a fallback / cross-check, not confirmed for gric.
    """

    app_secret: str = ""        # HMAC-SHA256 key for X-SIGNATURE
    encrypt_key: str = ""       # AES key for X-VEHICLE-IDENTIFIER (VIN)
    encrypt_iv: str = ""        # AES IV for the VIN
    login_client_id: str = ""   # clientId for /auth/accessCode (white-box in app)
    legacy_app_secret: str = "890efe3207af95348b95f66b2ee7da04"
    legacy_vin_key: str = "a01a6db985a2f5d4"
    legacy_vin_iv: str = "ed446b8b8845013d"


@dataclass
class DeviceInfo:
    """Device identity sent in gateway and TSP headers."""

    device_id: str = ""         # utdid; stable per install
    model: str = "ZeekrCloud"   # phone_model / X-DEVICE-MODEL
    brand: str = "generic"      # X-DEVICE-BRAND
    os_version: str = "34"      # phone_version
    app_version: str = "5.0.8"  # app_version / X-APP-VERSION
    # China build: the account accepts only mainland numbers.
    # classes24 LoginSdkKt.REGIN_CODE_MAINLAND = "+86". mobile is the 11-digit
    # number without the country code.
    region_code: str = "+86"


@dataclass
class Tokens:
    """Live session tokens (gateway JWT + TSP access/refresh)."""

    jwt_token: str = ""                 # gateway Authorization (from mobile login)
    user_id: str = ""
    access_token: str = ""              # TSP / new-API Authorization
    refresh_token: str = ""
    # Legacy new-API refresh returns *absolute* epoch ms here (R6), not seconds.
    expires_in: Optional[int] = None
    refresh_expires_in: Optional[int] = None
    # Legacy scheme (api.zeekrline.com) extra tokens; unused by the 5.0.8 path.
    client_id: str = ""
    legacy_access_token: str = ""
    legacy_refresh_token: str = ""


def jwt_exp(token: str) -> Optional[float]:
    """``exp`` claim (epoch seconds) of a JWT, or None if not a readable JWT.

    No signature check — only to schedule refreshes. Legacy new-API tokens are
    Keycloak JWTs: access 7 days, refresh 30 days (observed 2026-11-16, R6).
    """
    import base64

    parts = (token or "").split(".")
    if len(parts) < 2:
        return None
    seg = parts[1] + "=" * (-len(parts[1]) % 4)
    try:
        exp = json.loads(base64.urlsafe_b64decode(seg)).get("exp")
    except (ValueError, TypeError):
        return None
    if exp is None:
        return None
    exp = float(exp)
    return exp / 1000 if exp > 1e11 else exp


@dataclass
class VehicleRef:
    """Minimal vehicle identity needed to sign TSP vehicle calls."""

    vin: str = ""
    tsp_platform: str = ""   # X-TSP-PLATFORM -> picks the gric host
    brand: str = ""
    series: str = ""
    model: str = ""
    # From the legacy vehicle-list (R4): plateNo, displayOSVersion, nickName
    # (the name the owner gave the car in the app; often empty).
    plate_no: str = ""
    os_version: str = ""
    nick_name: str = ""


@dataclass
class Account:
    """Everything the client needs to make signed calls, persisted together."""

    mobile: str = ""
    secrets: SigningSecrets = field(default_factory=SigningSecrets)
    device: DeviceInfo = field(default_factory=DeviceInfo)
    tokens: Tokens = field(default_factory=Tokens)
    vehicles: List[VehicleRef] = field(default_factory=list)

    # --- persistence -------------------------------------------------------
    @classmethod
    def path_for(cls, name: str = "account") -> Path:
        return SECRETS_DIR / f"{name}.json"

    @classmethod
    def load(cls, name: str = "account") -> "Account":
        path = cls.path_for(name)
        if not path.exists():
            return cls()
        raw = json.loads(path.read_text("utf-8"))
        return cls(
            mobile=raw.get("mobile", ""),
            secrets=SigningSecrets(**raw.get("secrets", {})),
            device=DeviceInfo(**raw.get("device", {})),
            tokens=Tokens(**raw.get("tokens", {})),
            vehicles=[VehicleRef(**v) for v in raw.get("vehicles", [])],
        )

    def save(self, name: str = "account") -> Path:
        SECRETS_DIR.mkdir(parents=True, exist_ok=True)
        path = self.path_for(name)
        path.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), "utf-8")
        os.chmod(path, 0o600)
        return path

    # --- convenience -------------------------------------------------------
    def host_for_vehicle(self, vehicle: VehicleRef) -> str:
        """Pick the per-VIN TSP host from the vehicle's tsp_platform."""
        platform = (vehicle.tsp_platform or "").upper()
        if platform in ("G", "GEELY"):
            return const.HOST_TSP_G
        if platform in ("HF",):
            return const.HOST_TSP_HF
        # Default to the Zeekr platform.
        return const.HOST_TSP_Z
