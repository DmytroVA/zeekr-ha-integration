"""Exceptions for the Zeekr cloud client."""

from __future__ import annotations

from typing import Optional

from . import const


class ZeekrError(Exception):
    """Base class for all client errors."""


class ZeekrHttpError(ZeekrError):
    """Transport-level failure (connection, timeout, non-JSON response)."""


class ZeekrApiError(ZeekrError):
    """The API returned a non-success business code."""

    def __init__(self, code: Optional[str], message: str, path: str = "") -> None:
        self.code = code
        self.path = path
        super().__init__(f"{path}: [{code}] {message}" if path else f"[{code}] {message}")


class ZeekrAuthError(ZeekrApiError):
    """Token missing, expired, or the account was kicked to another device."""


_KICK_CODES = {
    const.NET_CODE_TOKEN_KICK,
    const.NET_CODE_TOKEN_OFF,
    const.NET_CODE_TOKEN_FAILED,
    const.NET_CODE_TOKEN_EXPIRE,
}


def raise_for_code(code: Optional[str], message: str, path: str = "") -> None:
    """Raise the right exception for a business code (``000000`` is success)."""
    if code in (None, const.NET_CODE_SUCCESS):
        return
    if code in _KICK_CODES:
        raise ZeekrAuthError(code, message, path)
    raise ZeekrApiError(code, message, path)
