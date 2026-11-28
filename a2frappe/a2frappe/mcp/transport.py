"""Pure-Frappe Streamable HTTP transport for /mcp and whitelisted fallback."""

from __future__ import annotations

import json
import secrets
import sys
import threading
import time
from typing import Any

from werkzeug.wrappers import Response

from a2frappe.a2frappe.doctype.a2frappe_settings.a2frappe_settings import (
    get_a2frappe_settings,
)
from a2frappe.a2frappe.mcp.auth import authenticate_request
from a2frappe.a2frappe.mcp.server import PARSE_ERROR, McpServer

try:
    import frappe
except ImportError:  # pragma: no cover - standalone test fallback
    frappe = None  # type: ignore[assignment]


SESSION_HEADER = "Mcp-Session-Id"
DEFAULT_SESSION_TTL_SECONDS = 3600


def _get_frappe():
    return frappe if frappe is not None else sys.modules.get("frappe")


def _whitelist_decorator():
    if frappe is not None and hasattr(frappe, "whitelist"):
        return frappe.whitelist(allow_guest=True)

    def _identity(fn):
        return fn

    return _identity


class SessionStore:
    """MCP session store backed by Frappe Redis cache with in-memory fallback."""

    def __init__(self, ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS) -> None:
        self._ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._memory: dict[str, dict[str, Any]] = {}

    def _cache_key(self, session_id: str) -> str:
        return f"a2f:mcp_session:{session_id}"

    def _get_cache(self):
        frappe_mod = _get_frappe()
        if frappe_mod is None:
            return None
        cache = getattr(frappe_mod, "cache", None)
        if callable(cache):
            try:
                cache = cache()
            except Exception:
                return None
        if cache is not None and hasattr(cache, "get_value") and hasattr(cache, "set_value"):
            return cache
        return None

    def create(self, user: str) -> str:
        session_id = secrets.token_urlsafe(24)
        record = {
            "user": user,
            "created_at": time.time(),
            "expires_at": time.time() + self._ttl_seconds,
        }
        cache = self._get_cache()
        if cache is not None:
            try:
                cache.set_value(
                    self._cache_key(session_id),
                    json.dumps(record),
                    expires_in_sec=self._ttl_seconds,
                )
                return session_id
            except Exception:
                pass

        with self._lock:
            self._memory[session_id] = record
        return session_id

    def get(self, session_id: str) -> dict[str, Any] | None:
        cache = self._get_cache()
        if cache is not None:
            try:
                raw = cache.get_value(self._cache_key(session_id))
                if raw is None:
                    return None
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8")
                return json.loads(raw) if isinstance(raw, str) else dict(raw)
            except Exception:
                pass

        with self._lock:
            record = self._memory.get(session_id)
            if not record:
                return None
            if record.get("expires_at", 0) <= time.time():
                self._memory.pop(session_id, None)
                return None
            return dict(record)

    def delete(self, session_id: str) -> bool:
        deleted = False
        cache = self._get_cache()
        if cache is not None:
            try:
                existing = self.get(session_id)
                if existing is not None:
                    if hasattr(cache, "delete_value"):
                        cache.delete_value(self._cache_key(session_id))
                    elif hasattr(cache, "delete_key"):
                        cache.delete_key(self._cache_key(session_id))
                    deleted = True
            except Exception:
                pass

        with self._lock:
            if session_id in self._memory:
                self._memory.pop(session_id, None)
                deleted = True
        return deleted


_DEFAULT_SESSION_STORE = SessionStore()


def _json_response(
    payload: Any,
    *,
    status: int = 200,
    headers: dict[str, str] | None = None,
) -> Response:
    return Response(
        response=json.dumps(payload),
        status=status,
        content_type="application/json",
        headers=headers or {},
    )


def _get_header(headers: Any, name: str) -> str | None:
    if not headers:
        return None
    target = name.lower()
    for key, value in headers.items():
        if str(key).lower() == target:
            return value
    return None


def _is_initialize_success(request_payload: Any, response_payload: Any) -> bool:
    return (
        isinstance(request_payload, dict)
        and request_payload.get("method") == "initialize"
        and isinstance(response_payload, dict)
        and "result" in response_payload
    )


def _validate_session_header(
    headers: Any,
    *,
    user: str,
    store: SessionStore,
) -> tuple[str | None, Response | None]:
    session_id = _get_header(headers, SESSION_HEADER)
    if not session_id:
        return None, None
    record = store.get(session_id.strip())
    if not record or record.get("user") != user:
        return None, _json_response(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32001, "message": "Invalid or expired MCP session"},
            },
            status=404,
        )
    return session_id.strip(), None


def dispatch_http_request(
    request: Any,
    *,
    server: McpServer | None = None,
    session_store: SessionStore | None = None,
) -> Response:
    """Handle Streamable HTTP /mcp requests and return a raw Werkzeug Response."""
    auth_result = authenticate_request(request)
    if not auth_result.authenticated or not auth_result.user:
        return _json_response(
            {
                "error": "unauthorized" if auth_result.status_code == 401 else "csrf_error",
                "error_description": auth_result.error or "Authentication required",
            },
            status=auth_result.status_code,
            headers=auth_result.headers,
        )

    settings = get_a2frappe_settings()
    if not settings.get("enabled", 1):
        return _json_response(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32000, "message": "A2Frappe MCP endpoint is disabled in A2Frappe Settings"},
            },
            status=503,
        )

    store = session_store or _DEFAULT_SESSION_STORE
    mcp_server = server or McpServer()
    method = str(getattr(request, "method", "GET") or "GET").upper()
    headers = getattr(request, "headers", {}) or {}

    if method == "POST":
        session_id, session_err = _validate_session_header(
            headers, user=auth_result.user, store=store
        )
        if session_err is not None:
            return session_err

        raw_body = request.get_data(as_text=True) if hasattr(request, "get_data") else ""
        if not raw_body or not raw_body.strip():
            return _json_response(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": PARSE_ERROR, "message": "Parse error: empty request body"},
                },
                status=400,
            )

        try:
            payload = json.loads(raw_body)
        except json.JSONDecodeError as exc:
            return _json_response(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": PARSE_ERROR, "message": f"Parse error: {exc}"},
                },
                status=400,
            )

        response_payload = mcp_server.handle_payload(payload, user=auth_result.user)
        resp_headers: dict[str, str] = {}
        if session_id:
            resp_headers[SESSION_HEADER] = session_id

        if response_payload is None:
            return Response(
                response="",
                status=202,
                content_type="application/json",
                headers=resp_headers,
            )

        if not session_id and _is_initialize_success(payload, response_payload):
            resp_headers[SESSION_HEADER] = store.create(auth_result.user)

        return _json_response(response_payload, status=200, headers=resp_headers)

    if method == "GET":
        accept = (_get_header(headers, "Accept") or "").lower()
        if "text/event-stream" in accept:
            session_id, session_err = _validate_session_header(
                headers, user=auth_result.user, store=store
            )
            if session_err is not None:
                return session_err
            sse_headers = {"Cache-Control": "no-cache"}
            if session_id:
                sse_headers[SESSION_HEADER] = session_id
            return Response(
                response=": connected\n\n",
                status=200,
                content_type="text/event-stream",
                headers=sse_headers,
            )

        return _json_response(
            {"error": "method_not_allowed", "error_description": "Use POST /mcp for JSON-RPC requests"},
            status=405,
            headers={"Allow": "POST, DELETE"},
        )

    if method == "DELETE":
        session_id = _get_header(headers, SESSION_HEADER)
        if not session_id or not session_id.strip():
            return _json_response(
                {"error": "bad_request", "error_description": f"Missing {SESSION_HEADER} header"},
                status=400,
            )
        session_id = session_id.strip()
        record = store.get(session_id)
        if not record or record.get("user") != auth_result.user:
            return _json_response(
                {"error": "not_found", "error_description": "MCP session not found"},
                status=404,
            )
        store.delete(session_id)
        return _json_response({"ok": True, "session_id": session_id}, status=200)

    return _json_response(
        {"error": "method_not_allowed", "error_description": f"Unsupported HTTP method: {method}"},
        status=405,
        headers={"Allow": "POST, GET, DELETE"},
    )


class McpEndpointRenderer:
    """Frappe page_renderer handling /mcp with raw Werkzeug JSON-RPC responses."""

    def __init__(self, path: str, http_status_code: int | None = None) -> None:
        self.path = path
        self.http_status_code = http_status_code

    def can_render(self) -> bool:
        normalized = (self.path or "").strip("/")
        return normalized == "mcp"

    def render(self) -> Response:
        frappe_mod = _get_frappe()
        request = getattr(frappe_mod, "request", None) if frappe_mod is not None else None
        return dispatch_http_request(request)


@_whitelist_decorator()
def handle_rpc() -> Response:
    """Whitelisted fallback at /api/method/a2frappe.a2frappe.mcp.transport.handle_rpc."""
    frappe_mod = _get_frappe()
    request = getattr(frappe_mod, "request", None) if frappe_mod is not None else None
    return dispatch_http_request(request)
