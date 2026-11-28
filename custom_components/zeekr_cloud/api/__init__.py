"""Vendored Zeekr cloud client (legacy login scheme) — do not edit here.

Source: the private ``zeekr-cloud`` repository, ``zeekr_cloud/`` package
(see VENDORED.md). Regenerate with ``tools/vendor_ha.py`` there.
"""

from . import const, errors, signing
from .legacy import LegacyZeekrClient
from .session import Account, DeviceInfo, Tokens, VehicleRef, jwt_exp

__all__ = [
    "Account",
    "DeviceInfo",
    "LegacyZeekrClient",
    "Tokens",
    "VehicleRef",
    "const",
    "errors",
    "jwt_exp",
    "signing",
]
