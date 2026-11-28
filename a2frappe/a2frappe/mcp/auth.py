"""Authentication and CSRF isolation helpers for the A2Frappe MCP endpoint."""

from __future__ import annotations

import hmac
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping

try:
    import frappe
except ImportError:  # pragma: no cover - standalone test fallback
    frappe = None  # type: ignore[assignment]


_NO_DB = object()
_MUTATING_METHODS = frozenset({"POST", "PUT", "DELETE", "PATCH"})


@dataclass(frozen=True)
class AuthResult:
    """Outcome of authenticating an incoming HTTP request to the MCP endpoint."""

    authenticated: bool
    user: str | None
    auth_method: str
    error: str | None = None
    status_code: int = 200
    headers: dict[str, str] = field(default_factory=dict)


def _get_frappe():
    return frappe if frappe is not None else sys.modules.get("frappe")


def _get_header(headers: Mapping[str, str] | None, name: str) -> str | None:
    if not headers:
        return None
    target = name.lower()
    for key, value in headers.items():
        if str(key).lower() == target:
            return value
    return None


def extract_bearer_token(headers: Mapping[str, str] | None) -> tuple[bool, str | None]:
    """Return ``(has_bearer_scheme, token_or_none)`` from HTTP headers."""
    auth_header = _get_header(headers, "Authorization")
    if not auth_header:
        return False, None

    parts = auth_header.strip().split(None, 1)
    if not parts or parts[0].lower() != "bearer":
        return False, None

    if len(parts) < 2 or not parts[1].strip():
        return True, None
    return True, parts[1].strip()


def _parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _lookup_oauth_bearer_token(token: str) -> Any:
    """Look up an OAuth Bearer Token record in Frappe DB.

    Returns:
        dict with user/status/expiration_time if found,
        None if DB is active and token does not exist,
        _NO_DB if Frappe DB is not initialized (e.g. standalone unit tests).
    """
    frappe_mod = _get_frappe()
    db = getattr(frappe_mod, "db", None) if frappe_mod is not None else None
    if db is None or not hasattr(db, "get_value"):
        return _NO_DB

    try:
        record = db.get_value(
            "OAuth Bearer Token",
            {"access_token": token},
            ["user", "status", "expiration_time"],
            as_dict=True,
        )
    except Exception:
        return _NO_DB

    return record


def _validate_bearer_record(record: Mapping[str, Any]) -> tuple[bool, str | None, str | None]:
    """Validate status, expiration, and user on an OAuth Bearer Token record."""
    user = record.get("user")
    if not user or user == "Guest":
        return False, None, "Token is not bound to an authenticated user"

    status = record.get("status")
    if status is not None and status != "Active":
        return False, None, "Bearer token is not active"

    expires_at = _parse_datetime(record.get("expiration_time"))
    if expires_at is not None and expires_at <= datetime.now(timezone.utc):
        return False, None, "Bearer token has expired"

    return True, str(user), None


def _set_frappe_user(frappe_mod: Any, user: str) -> None:
    if frappe_mod is None:
        return
    if hasattr(frappe_mod, "set_user") and callable(frappe_mod.set_user):
        try:
            frappe_mod.set_user(user)
            return
        except Exception:
            pass
    session = getattr(frappe_mod, "session", None)
    if session is not None:
        try:
            session.user = user
        except Exception:
            pass


def _mark_stateless_bearer(frappe_mod: Any) -> None:
    """Ensure stateless Bearer requests do not fail browser CSRF validation."""
    if frappe_mod is None:
        return
    flags = getattr(frappe_mod, "flags", None)
    if flags is not None:
        try:
            flags.ignore_csrf = True
        except Exception:
            pass


def _unauthorized(description: str, error_code: str | None = None) -> AuthResult:
    challenge = f'Bearer error="{error_code}"' if error_code else "Bearer"
    return AuthResult(
        authenticated=False,
        user=None,
        auth_method="none",
        error=description,
        status_code=401,
        headers={"WWW-Authenticate": challenge},
    )


def _check_cookie_csrf(
    frappe_mod: Any,
    headers: Mapping[str, str] | None,
    cookies: Mapping[str, str] | None,
    method: str,
) -> AuthResult | None:
    """Verify X-Frappe-CSRF-Token for mutating cookie-authenticated requests."""
    if method.upper() not in _MUTATING_METHODS:
        return None

    # Token-based Authorization headers (e.g. "Authorization: token k:s") are stateless.
    auth_header = _get_header(headers, "Authorization")
    if auth_header:
        return None

    flags = getattr(frappe_mod, "flags", None)
    conf = getattr(frappe_mod, "conf", None)
    if getattr(flags, "ignore_csrf", False) or getattr(conf, "ignore_csrf", False):
        return None

    session = getattr(frappe_mod, "session", None)
    session_data = getattr(session, "data", None)
    expected_csrf = None
    if isinstance(session_data, Mapping):
        expected_csrf = session_data.get("csrf_token")
    elif session_data is not None:
        expected_csrf = getattr(session_data, "csrf_token", None)

    has_sid_cookie = bool(cookies and cookies.get("sid") and cookies.get("sid") != "Guest")
    if not expected_csrf and not has_sid_cookie:
        return None

    if expected_csrf:
        provided_csrf = _get_header(headers, "X-Frappe-CSRF-Token")
        if not provided_csrf or not hmac.compare_digest(str(provided_csrf), str(expected_csrf)):
            return AuthResult(
                authenticated=False,
                user=None,
                auth_method="session",
                error="Invalid or missing CSRF token",
                status_code=400,
                headers={},
            )

    return None


def authenticate_request(
    request: Any = None,
    *,
    require_csrf_for_cookie: bool = True,
) -> AuthResult:
    """Authenticate an MCP HTTP request via OAuth 2.0 Bearer or Frappe Desk session.

    - Rejects unauthenticated / ``Guest`` callers with HTTP 401 + ``WWW-Authenticate: Bearer``.
    - Allows stateless ``Authorization: Bearer <token>`` POSTs without browser CSRF errors.
    - Preserves CSRF validation for cookie-based Desk sessions on mutating HTTP methods.
    """
    frappe_mod = _get_frappe()
    req = request if request is not None else getattr(frappe_mod, "request", None)

    headers = getattr(req, "headers", None) if req is not None else None
    cookies = getattr(req, "cookies", None) if req is not None else None
    method = str(getattr(req, "method", "POST") or "POST").upper()

    has_bearer, bearer_token = extract_bearer_token(headers)
    if has_bearer:
        if not bearer_token:
            return _unauthorized("Invalid or empty Bearer token", error_code="invalid_token")

        record = _lookup_oauth_bearer_token(bearer_token)
        if record is _NO_DB:
            session = getattr(frappe_mod, "session", None)
            session_user = getattr(session, "user", None)
            if session_user and session_user != "Guest":
                _mark_stateless_bearer(frappe_mod)
                return AuthResult(authenticated=True, user=str(session_user), auth_method="bearer")
            return _unauthorized("Bearer token could not be validated", error_code="invalid_token")

        if not record:
            return _unauthorized("Invalid Bearer token", error_code="invalid_token")

        valid, user, err = _validate_bearer_record(record)
        if not valid or not user:
            return _unauthorized(err or "Invalid Bearer token", error_code="invalid_token")

        _set_frappe_user(frappe_mod, user)
        _mark_stateless_bearer(frappe_mod)
        return AuthResult(authenticated=True, user=user, auth_method="bearer")

    session = getattr(frappe_mod, "session", None) if frappe_mod is not None else None
    user = getattr(session, "user", None) if session is not None else None
    if not user or user == "Guest":
        return _unauthorized("Authentication required")

    if require_csrf_for_cookie and frappe_mod is not None:
        csrf_failure = _check_cookie_csrf(frappe_mod, headers, cookies, method)
        if csrf_failure is not None:
            return csrf_failure

    return AuthResult(authenticated=True, user=str(user), auth_method="session")
