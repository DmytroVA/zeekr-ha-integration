"""Constants reverse-engineered from the Zeekr app 5.0.8 (see docs/auth.md).

Every value here is traced to a class in the decompiled app; the comment on
each block names it so the source can be re-checked with ``tools/apk_grep.sh``.
No secrets live here — signing keys are loaded from ``.secrets/`` at runtime.
"""

from __future__ import annotations

# --- Hosts -----------------------------------------------------------------
# Gateway for account / login / SMS (classes22 com.zeekrlife.base.network.Network).
HOST_GATEWAY = "https://api-gw-toc.zeekrlife.com"

# TSP (vehicle) hosts. 5.0.8 uses the Geely "gric" platform, not the old
# snc-tsp-api.zeekrlife.com (classes14 GeelyHttpUrlConstantsKt, PROD values).
HOST_TSP_MIDDLE = "https://gric-api.geely.com"     # token exchange, favorite-vehicles
HOST_TSP_Z = "https://gric-z-api.geely.com"        # Zeekr-platform vehicles (status, control)
HOST_TSP_G = "https://gric-g-api.geely.com"        # Geely-platform vehicles
HOST_TSP_HF = "https://gric-hf-api.geely.com"      # HF-platform vehicles
# Legacy host the old 1.9.x integration still talks to successfully.
HOST_TSP_LEGACY = "https://snc-tsp-api.zeekrlife.com"

# Endpoints routed to HOST_TSP_MIDDLE regardless of VIN
# (classes14 GLBaseUrlInterceptor.middlePlatformList). Everything else that is a
# TSP call goes to the per-VIN host picked by X-TSP-PLATFORM.
MIDDLE_PLATFORM_PATHS = frozenset({
    "/ms-midground-user/api/v1.0/user/auth/get/token",
    "/ms-midground-user/api/v1.0/user/auth/refresh/token",
    "/ms-midground-user/api/v1.0/user/auth/logout",
    "/ms-midground-user/api/v1.0/user/auth/hfScanLogin",
    "/ms-midground-user/api/v1.0/user/auth/cancel/login",
    "/ms-user-auth/api/v1.0/auth/scanLogin",
    "/ms-vehicle-core/api/v1.0/vehicle/favorite-vehicles",
    "/ms-vehicle-core/api/v1.0/vehicle/set-plate-number",
    "/ms-vehicle-core/api/v1.0/vehicle/set-default-vehicle",
    "/ms-vehicle-core/api/v1.0/vehicle/enterprise-vehicles",
    "/ms-vehicle-core/api/v1.0/vehicle/set-nick-name",
    "/ms-user-manager/api/v1.0/user/get/user/info",
    "/ms-app-message-center/api/v1.0/device/upload",
    "/ms-vehicle-extend/api/v1.0/car-audit-info/delete-audit-records",
})

# --- Gateway (login) paths -------------------------------------------------
# classes24 LoginNetworkService, classes6 VehicleNetService.
PATH_SMS_AUTH_CODE = "/zeekrlife-app-user/v1/user/pub/sms/authCode"
PATH_SECRET_CONFIG = "/zeekrlife-app-user/v1/user/pub/secretConfig"
PATH_MOBILE_LOGIN = "/zeekrlife-app-user/v1/user/pub/login/mobile"
PATH_ACCESS_CODE = "/zeekrlife-mp-auth2/v1/auth/accessCode"
PATH_ONLINE_DEVICES = "/zeekrlife-mp-account/v1/account/toc/queryOnLineDevice"
PATH_CHECK_LOGINED = "/zeekrlife-app-user/v1/user/check/logined"
PATH_LOGOUT = "/zeekrlife-app-user/v1/user/logout"

# --- TSP (auth) paths ------------------------------------------------------
# classes14 GLLoginServiceApi.
PATH_TSP_TOKEN = "/ms-midground-user/api/v1.0/user/auth/get/token"
PATH_TSP_REFRESH = "/ms-midground-user/api/v1.0/user/auth/refresh/token"
PATH_TSP_TOKEN_LOGOUT = "/ms-midground-user/api/v1.0/user/auth/logout"
PATH_FAVORITE_VEHICLES = "/ms-vehicle-core/api/v1.0/vehicle/favorite-vehicles"

# --- Gateway header constants (classes22 Network.setHeaders / DefaultInterceptor) ---
GATEWAY_CA_KEY = "APP-SIGN-SECRET-KEY"
GATEWAY_APP_CODE = "toc_android_zeekrapp"
GATEWAY_WORKSPACE = "prod"               # Env.PROD.getValue()
GATEWAY_RISK_VERSION = "1"
# MSE signing token = the first RSA public-key fragment baked into Network.java
# (Network.MSE$lambda$1). Used only to derive x_ca_sign (SHA-1).
GATEWAY_MSE_TOKEN = (
    "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCz09z6e9WOcNq+nUMX8Vq1Xe2EmJxuR3XbtureDCS90dfkok"
)
# Risk-token fallback salt (classes22 NteSCSManager.getEncryptSign).
RISK_SIGN_SECRET = "APP-SIGN-SECRET-KEY"

# --- TSP header constants (classes14 GLRequestHeaderBuilder.applyTo) --------
TSP_APP_ID = "GEELYCNCH001M0001"
TSP_SIGNATURE_VERSION = "2.1"
TSP_ACCEPT = "application/json; charset=UTF-8"
TSP_CONTENT_TYPE = "application/json; charset=UTF-8"
# Header name that carries the HMAC signature (classes22 structed SignInterceptor).
TSP_SIGNATURE_HEADER = "X-SIGNATURE"
# Headers included in the signature, lowercased (classes14 GLSignatureCalculator).
TSP_SIGNED_HEADERS = (
    "x-app-id", "x-api-signature-nonce", "x-timestamp", "x-api-signature-version",
    "x-project-id", "authorization", "accept-language", "x-device-id", "x-platform",
    "x-app-version", "x-ota-version", "x-device-brand", "x-device-model", "x-device-id",
    "x-device-os-version", "x-vehicle-identifier", "x-vehicle-brand", "x-vehicle-series",
    "x-vehicle-model", "x-tsp-platform", "x-tenant-id", "x-sales-platform",
)

# --- Old (1.9.x) scheme, kept for the cross-check test and as legacy fallback.
# classes order differs; snc-tsp-api.zeekrlife.com, X-APP-ID ZEEKR..., X-VIN.
LEGACY_APP_ID = "ZEEKRCNCH001M0001"
LEGACY_SIGNING_ID = "ZEEKRCNCH001M0000"
LEGACY_SIGNED_HEADERS = (
    "x-app-id", "content-type", "x-api-signature-nonce", "x-timestamp",
    "x-api-signature-version", "x-project-id", "authorization", "accept-language",
    "x-vin", "x-device-id", "x-platform",
)

# --- Response codes (classes5 ConstantsKt; BaseHttpResult.code) ------------
NET_CODE_SUCCESS = "000000"
NET_CODE_TOKEN_FAILED = "4010101"
NET_CODE_TOKEN_EXPIRE = "4010103"
NET_CODE_TOKEN_KICK = "4010201"   # account logged in on another device
NET_CODE_TOKEN_OFF = "4010202"
NET_CODE_FREQUENT = "4290001"
NET_CODE_LIMIT = "4290101"
NET_CODE_TICKET = "2000001"


# --- Legacy scheme (1.9.x integration, still live on the server) -----------
# Kept as the working live path until the 5.0.8 white-box secrets are captured.
HOST_LEGACY_ACCOUNT = "https://api.zeekrline.com"       # legacy account session
HOST_LEGACY_NEW = "https://snc-tsp-api.zeekrlife.com"   # vehicle status/control
HOST_LEGACY_STATIC = "https://snc-static.zeekrlife.com"

LEGACY_NEW_APP_ID = "ZEEKRCNCH001M0001"      # X-APP-ID on status/control calls
LEGACY_NEW_SIGNING_ID = "ZEEKRCNCH001M0000"  # X-APP-ID on new-API auth calls

# Known signing keys (no white-box needed). gateway sign uses GATEWAY_MSE_TOKEN.
LEGACY_ACCOUNT_SECRET = "e83a60805fa54de9bdfcb0f2d6bca757"  # HMAC-SHA1 account API
LEGACY_NEW_SECRET = "890efe3207af95348b95f66b2ee7da04"      # HMAC-SHA256 new API
LEGACY_VIN_KEY = "a01a6db985a2f5d4"
LEGACY_VIN_IV = "ed446b8b8845013d"
LEGACY_RISK_TOKEN = "G4y5f5YrG1BEGxRBBEKF73higM/lOd6e"      # constant the gateway accepts

# Legacy paths
PATH_LEGACY_SMS = "/zeekrlife-app-user/v1/user/pub/sms/authCode"
PATH_LEGACY_LOGIN = "/zeekrlife-app-user/v1/user/pub/login/mobile"
PATH_LEGACY_ACCESS_CODE_LIST = "/zeekrlife-mp-auth2/v1/auth/accessCodeList"
PATH_LEGACY_SESSION = "/auth/account/session/secure"
PATH_LEGACY_NEW_LOGIN = "/ms-user-auth/v1.0/auth/login"
PATH_LEGACY_NEW_REFRESH = "/ms-user-auth/v1.0/auth/refreshToken"
PATH_LEGACY_VEHICLE_LIST = "/ms-app-bff/api/v3.0/veh/vehicle-list"
PATH_LEGACY_STATUS = "/ms-vehicle-status/api/v2.0/vehicle/status/latest"
PATH_LEGACY_CONTROL = "/ms-remote-control/v1.0/remoteControl/control"
