"""Account (tokens, device, vehicles) <-> config entry data.

The config entry is the only place tokens live: the refresh token rotates on
every refresh, so each change is written back at once (losing it = SMS login).
"""

from __future__ import annotations

from dataclasses import asdict, fields
from typing import Any

from .api import Account, DeviceInfo, Tokens, VehicleRef


def _pick(cls, raw: Any) -> dict:
    """Only the fields the dataclass knows (account.json may carry more or fewer)."""
    if not isinstance(raw, dict):
        return {}
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in raw.items() if k in names}


def account_from_data(raw: dict) -> Account:
    """Build an Account from entry data or a pasted ``.secrets/account.json``."""
    return Account(
        mobile=str(raw.get("mobile") or ""),
        device=DeviceInfo(**_pick(DeviceInfo, raw.get("device"))),
        tokens=Tokens(**_pick(Tokens, raw.get("tokens"))),
        vehicles=[VehicleRef(**_pick(VehicleRef, v)) for v in raw.get("vehicles") or []
                  if isinstance(v, dict) and v.get("vin")],
    )


def account_to_data(account: Account) -> dict:
    """Serializable form for the config entry (signing secrets are constants, not stored)."""
    data = asdict(account)
    data.pop("secrets", None)
    return data


def vehicle(account: Account, vin: str) -> VehicleRef:
    for ref in account.vehicles:
        if ref.vin == vin:
            return ref
    return VehicleRef(vin=vin)
