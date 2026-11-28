"""Request signing for the Zeekr/Geely cloud, ported from the app 5.0.8.

Each function names the decompiled class it reproduces. Verified against the
old integration's ``signing.py`` in ``tests/test_signing.py``; the TSP scheme
matches ``com.geely.snc.network.http.biz.utils.GLSignatureCalculator``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Any, Iterable, Mapping, Optional
from urllib.parse import urlencode

from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.serialization import load_der_public_key

from . import const


# --- Gateway (account / login) --------------------------------------------
def gateway_sign(mse_token: str, timestamp: str, nonce: str) -> str:
    """x_ca_sign: SHA-1 over the sorted (nonce, timestamp, mseToken) join.

    classes5 com.zeekrlife.sdk.net.util.SHASignUtils.sign + DefaultInterceptor:
    the three strings are sorted lexicographically, concatenated, SHA-1'd, and
    rendered as uppercase hex.
    """
    combined = "".join(sorted((nonce, timestamp, mse_token)))
    return hashlib.sha1(combined.encode("utf-8")).hexdigest().upper()


def _first_and_last(text: str) -> str:
    """classes22 NteSCSManager.getFirstAndLast: first + last character."""
    if not text:
        return ""
    return text[0] + text[-1]


def risk_token_fallback(
    timestamp: str,
    version_name: str,
    model: str,
    utdid: str,
    secret: str = const.RISK_SIGN_SECRET,
) -> str:
    """riskToken used when the NetEase anti-fraud SDK is unavailable.

    classes22 NteSCSManager.getEncryptSign — the app's own fallback path. The
    SDK token is preferred in the app, but a headless client cannot produce it,
    so we always send this ``ENC:`` form.
    """
    upper = hashlib.md5(
        ("android" + version_name + model + secret + timestamp).encode("utf-8")
    ).hexdigest().upper()
    lower = hashlib.sha1(utdid.encode("utf-8")).hexdigest().lower()
    aes_input = lower + (
        _first_and_last("android")
        + _first_and_last(version_name)
        + _first_and_last(model)
        + _first_and_last(secret)
    )
    # AES/ECB/PKCS5, key = the uppercase MD5 hex (32 bytes -> AES-256), hex out.
    key = upper.encode("utf-8")
    padder_len = 16 - (len(aes_input.encode("utf-8")) % 16)
    padded = aes_input.encode("utf-8") + bytes((padder_len,)) * padder_len
    encryptor = Cipher(algorithms.AES(key), modes.ECB()).encryptor()  # noqa: S305
    encrypted = encryptor.update(padded) + encryptor.finalize()
    return "ENC:" + encrypted.hex().lower()


def rsa_encrypt(data: str, public_key_b64: str) -> str:
    """Encrypt a value (the phone number) with the server's RSA public key.

    classes24 PhoneCodeViewModel.encryptWithPublicKey: RSA/ECB/PKCS1Padding,
    X.509 public key, base64 output. The key comes from ``secretConfig``.
    """
    der = base64.b64decode(public_key_b64)
    key = load_der_public_key(der)
    encrypted = key.encrypt(data.encode("utf-8"), padding.PKCS1v15())
    return base64.b64encode(encrypted).decode("ascii")


# --- TSP (vehicle) ---------------------------------------------------------
def encrypt_vin(vin: str, key: str, iv: str) -> str:
    """X-VEHICLE-IDENTIFIER: AES/CBC/PKCS5 of the VIN, base64.

    classes14 com.geely.snc.network.http.biz.utils.AESOperator.encrypt.
    """
    raw = vin.encode("utf-8")
    pad_len = 16 - (len(raw) % 16)
    padded = raw + bytes((pad_len,)) * pad_len
    encryptor = Cipher(
        algorithms.AES(key.encode("utf-8")), modes.CBC(iv.encode("utf-8"))
    ).encryptor()
    return base64.b64encode(encryptor.update(padded) + encryptor.finalize()).decode("ascii")


def _canonical_body(body: Optional[str]) -> str:
    """Base64(MD5(re-serialized JSON)) — GLSignatureCalculator body block.

    The app reparses the JSON with Gson (HTML escaping disabled) before MD5, so
    key order is preserved and no characters are escaped. ``json.dumps`` with
    ``ensure_ascii=False`` and compact separators reproduces this for the bodies
    the app sends (compact JSON, UTF-8 literals).
    """
    if body is None:
        return ""
    reserialized = json.dumps(
        json.loads(body), ensure_ascii=False, separators=(",", ":")
    )
    digest = hashlib.md5(reserialized.encode("utf-8")).digest()
    return base64.b64encode(digest).decode("ascii")


def _path_without_query(full_url: str) -> str:
    """Everything after the first ``.com``, query string stripped.

    classes14 GLSignatureCalculator: ``substring(indexOf(".com")+4, indexOf("?"))``.
    """
    idx = full_url.find(".com")
    tail = full_url[idx + 4:] if idx != -1 else full_url
    q = tail.find("?")
    return tail[:q] if q != -1 else tail


def _query_canonical(full_url: str) -> str:
    """Sorted ``k=v`` join of the query string with the app's escaping.

    classes14 GLSignatureCalculator.lambda-2: TreeMap sorts by key; each value
    has ``*``->%2A, ``%2F``->/, ``%3F``->? applied; pairs joined by ``&``.
    """
    q = full_url.find("?")
    if q == -1:
        return ""
    pairs = {}
    for part in full_url[q + 1:].split("&"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        pairs[k] = v
    out = []
    for k in sorted(pairs):
        v = pairs[k].replace("*", "%2A").replace("%2F", "/").replace("%3F", "?")
        out.append(f"{k}={v}")
    return "&".join(out)


def tsp_signature(
    app_secret: str,
    method: str,
    full_url: str,
    headers: Mapping[str, str],
    body: Optional[str],
    body_is_json: bool = True,
    signed_headers: Iterable[str] = const.TSP_SIGNED_HEADERS,
) -> str:
    """Compute the X-SIGNATURE value: Base64(HMAC-SHA256(app_secret, canonical)).

    Reproduces ``GLSignatureCalculator.computeSignature``. ``signed_headers`` is
    the lowercased allow-list; pass ``const.LEGACY_SIGNED_HEADERS`` for the old
    snc-tsp scheme (used by the cross-check test).
    """
    allow = set(signed_headers)

    # Header block: signed headers sorted by lowercased name, "name:value\n".
    # authorization / x-vin with empty value are skipped (app behaviour).
    selected = []
    for name, value in headers.items():
        low = name.lower()
        if low not in allow:
            continue
        if low in ("authorization", "x-vin", "x-vehicle-identifier") and not value:
            continue
        selected.append((low, value))
    selected.sort(key=lambda kv: kv[0])
    header_part = "".join(f"{low}:{value}\n" for low, value in selected)

    query_part = _query_canonical(full_url)
    body_part = _canonical_body(body) if (body_is_json and body is not None) else ""

    canonical = header_part
    if query_part:
        canonical += query_part + "\n"
    if body_part:
        canonical += body_part + "\n"
    canonical += method.upper() + "\n" + _path_without_query(full_url)

    mac = hmac.new(app_secret.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256)
    return base64.b64encode(mac.digest()).decode("ascii")


def build_canonical_string(
    method: str,
    full_url: str,
    headers: Mapping[str, str],
    body: Optional[str],
    body_is_json: bool = True,
    signed_headers: Iterable[str] = const.TSP_SIGNED_HEADERS,
) -> str:
    """Return the pre-HMAC canonical string (for debugging / test vectors)."""
    allow = set(signed_headers)
    selected = []
    for name, value in headers.items():
        low = name.lower()
        if low not in allow:
            continue
        if low in ("authorization", "x-vin", "x-vehicle-identifier") and not value:
            continue
        selected.append((low, value))
    selected.sort(key=lambda kv: kv[0])
    header_part = "".join(f"{low}:{value}\n" for low, value in selected)
    query_part = _query_canonical(full_url)
    body_part = _canonical_body(body) if (body_is_json and body is not None) else ""
    canonical = header_part
    if query_part:
        canonical += query_part + "\n"
    if body_part:
        canonical += body_part + "\n"
    canonical += method.upper() + "\n" + _path_without_query(full_url)
    return canonical


# --- Legacy account API (api.zeekrline.com) --------------------------------
# The old scheme the 1.9.x integration still uses live. Needs no white-box
# secret (keys are the known constants in LegacySecrets). Kept because the
# server still honours it; ported verbatim from that integration's signing.py.
def _compact_json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _encoded_query(params: Optional[Mapping[str, Any]]) -> str:
    if not params:
        return ""
    return urlencode([(k, params[k]) for k in sorted(params)], doseq=True)


def legacy_account_signature(
    method: str,
    path: str,
    params: Optional[Mapping[str, Any]],
    payload: Any,
    timestamp: str,
    nonce: str,
    secret: str,
) -> str:
    """HMAC-SHA1 signature for /auth/account/session/secure (x-signature)."""
    body = _compact_json(payload).encode("utf-8") if payload is not None else b""
    body_md5 = base64.b64encode(hashlib.md5(body).digest()).decode("ascii")
    canonical = "\n".join((
        "application/json;responseformat=3",
        f"x-api-signature-nonce:{nonce}",
        "x-api-signature-version:1.0",
        "",
        _encoded_query(params),
        body_md5,
        timestamp,
        method.upper(),
        path,
    ))
    sig = hmac.new(secret.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(sig).decode("ascii")


def legacy_account_canonical(
    method: str,
    path: str,
    params: Optional[Mapping[str, Any]],
    payload: Any,
    timestamp: str,
    nonce: str,
) -> str:
    """Return the pre-HMAC canonical string for the legacy account signature."""
    body = _compact_json(payload).encode("utf-8") if payload is not None else b""
    body_md5 = base64.b64encode(hashlib.md5(body).digest()).decode("ascii")
    return "\n".join((
        "application/json;responseformat=3",
        f"x-api-signature-nonce:{nonce}",
        "x-api-signature-version:1.0",
        "",
        _encoded_query(params),
        body_md5,
        timestamp,
        method.upper(),
        path,
    ))
