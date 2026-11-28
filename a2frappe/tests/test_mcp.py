"""Standalone unit & transport tests for A2Frappe MCP server, auth, resources, and DocTypes."""

from __future__ import annotations

import ast
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType, SimpleNamespace

from a2frappe.tests import pytest
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request, Response

import a2frappe.hooks as hooks
from a2frappe.a2frappe.doctype.a2frappe_audit_log.a2frappe_audit_log import (
    A2FrappeAuditLog,
    record_audit_log,
)
from a2frappe.a2frappe.doctype.a2frappe_settings.a2frappe_settings import (
    A2FrappeSettings,
    get_a2frappe_settings,
)
from a2frappe.a2frappe.mcp import auth, resources, server, transport


REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_request(
    method: str = "POST",
    path: str = "/mcp",
    body: Any = None,
    headers: dict[str, str] | None = None,
    cookies: dict[str, str] | None = None,
) -> Request:
    raw_data = ""
    if body is not None:
        raw_data = body if isinstance(body, str) else json.dumps(body)

    hdrs = dict(headers or {})
    if cookies:
        cookie_str = "; ".join(f"{k}={v}" for k, v in cookies.items())
        hdrs["Cookie"] = cookie_str

    builder = EnvironBuilder(
        path=path,
        method=method,
        data=raw_data,
        headers=hdrs,
        content_type="application/json" if raw_data else None,
    )
    return builder.get_request()


def _make_fake_frappe(
    *,
    user: str = "Guest",
    csrf_token: str | None = None,
    bearer_records: dict[str, dict] | None = None,
    settings_doc: Any = None,
    site_conf: dict | None = None,
) -> tuple[SimpleNamespace, list[dict]]:
    inserted_logs: list[dict] = []
    cache_store: dict[str, str] = {}
    bearer_map = bearer_records or {}

    class FakeCache:
        def get_value(self, key: str):
            return cache_store.get(key)

        def set_value(self, key: str, value: str, expires_in_sec: int | None = None):
            cache_store[key] = value

        def delete_value(self, key: str):
            cache_store.pop(key, None)

    class FakeDoc:
        def __init__(self, payload: dict):
            self.payload = payload

        def insert(self, ignore_permissions: bool = False):
            inserted_logs.append({"payload": self.payload, "ignore_permissions": ignore_permissions})

    class FakeDB:
        def get_value(self, doctype: str, filters: dict, fields: list[str], as_dict: bool = False):
            if doctype == "OAuth Bearer Token":
                return bearer_map.get(filters.get("access_token"))
            return None

        def commit(self):
            raise AssertionError("frappe.db.commit() must never be called")

    session_data = {}
    if csrf_token is not None:
        session_data["csrf_token"] = csrf_token

    fake = SimpleNamespace(
        session=SimpleNamespace(user=user, data=session_data),
        flags=SimpleNamespace(ignore_csrf=False),
        conf=dict(site_conf or {}),
        db=FakeDB(),
        cache=FakeCache(),
        request=None,
    )

    def set_user(new_user: str):
        fake.session.user = new_user

    def get_cached_doc(doctype: str):
        if doctype == "A2Frappe Settings" and settings_doc is not None:
            return settings_doc
        raise KeyError(doctype)

    def get_doc(payload: dict):
        return FakeDoc(payload)

    def throw(msg: str):
        raise ValueError(msg)

    fake.set_user = set_user
    fake.get_cached_doc = get_cached_doc
    fake.get_doc = get_doc
    fake.throw = throw
    return fake, inserted_logs


# ---------------------------------------------------------------------------
# Hooks & DocTypes
# ---------------------------------------------------------------------------


def test_hooks_registers_mcp_page_renderer():
    assert "a2frappe.a2frappe.mcp.transport.McpEndpointRenderer" in hooks.page_renderer


def test_settings_doctype_json_schema_and_defaults():
    json_path = (
        REPO_ROOT / "a2frappe" / "a2frappe" / "doctype" / "a2frappe_settings" / "a2frappe_settings.json"
    )
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["name"] == "A2Frappe Settings"
    assert data["module"] == "A2Frappe"
    assert data["issingle"] == 1

    fields = {f["fieldname"]: f for f in data["fields"]}
    assert fields["enabled"]["fieldtype"] == "Check"
    assert fields["enabled"]["default"] == "1"
    assert fields["write_gate_ttl_seconds"]["fieldtype"] == "Int"
    assert fields["write_gate_ttl_seconds"]["default"] == "600"
    assert fields["allow_direct_draft_creation"]["fieldtype"] == "Check"
    assert fields["allow_direct_draft_creation"]["default"] == "0"
    assert fields["audit_logging_enabled"]["fieldtype"] == "Check"
    assert fields["audit_logging_enabled"]["default"] == "1"


def test_settings_controller_validation():
    doc = A2FrappeSettings()
    doc.write_gate_ttl_seconds = 600
    doc.validate()

    doc.write_gate_ttl_seconds = 0
    with pytest.raises(ValueError):
        doc.validate()


def test_audit_log_doctype_json_and_no_commit():
    json_path = (
        REPO_ROOT / "a2frappe" / "a2frappe" / "doctype" / "a2frappe_audit_log" / "a2frappe_audit_log.json"
    )
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["name"] == "A2Frappe Audit Log"
    assert data["module"] == "A2Frappe"

    fieldnames = {f["fieldname"] for f in data["fields"]}
    assert fieldnames == {
        "user",
        "tool_name",
        "doctype_name",
        "docname",
        "status",
        "details",
        "timestamp",
    }

    settings_src = (
        REPO_ROOT / "a2frappe" / "a2frappe" / "doctype" / "a2frappe_settings" / "a2frappe_settings.py"
    ).read_text(encoding="utf-8")
    audit_src = (
        REPO_ROOT / "a2frappe" / "a2frappe" / "doctype" / "a2frappe_audit_log" / "a2frappe_audit_log.py"
    ).read_text(encoding="utf-8")
    for src in (settings_src, audit_src):
        tree = ast.parse(src)
        commit_calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "commit"
        ]
        assert commit_calls == []

    log_doc = A2FrappeAuditLog()
    log_doc.before_insert()
    assert getattr(log_doc, "timestamp", None)


def test_record_audit_log_safe_without_db_and_respects_toggle(monkeypatch):
    monkeypatch.delitem(sys.modules, "frappe", raising=False)
    assert record_audit_log(user="alice@example.com", tool_name="a2f_open_workspace") is False

    fake_frappe, logs = _make_fake_frappe(
        user="alice@example.com",
        settings_doc=SimpleNamespace(
            enabled=1,
            write_gate_ttl_seconds=600,
            allow_direct_draft_creation=0,
            audit_logging_enabled=1,
        ),
    )
    monkeypatch.setitem(sys.modules, "frappe", fake_frappe)
    assert (
        record_audit_log(
            user="alice@example.com",
            tool_name="a2f_query_doctype",
            doctype_name="Purchase Order",
            docname="PO-0001",
            status="success",
            details={"limit": 10},
        )
        is True
    )
    assert len(logs) == 1
    assert logs[0]["payload"]["doctype"] == "A2Frappe Audit Log"
    assert logs[0]["payload"]["tool_name"] == "a2f_query_doctype"

    # Disabled audit logging skips insert
    fake_frappe_disabled, logs_disabled = _make_fake_frappe(
        user="alice@example.com",
        settings_doc=SimpleNamespace(
            enabled=1,
            write_gate_ttl_seconds=600,
            allow_direct_draft_creation=0,
            audit_logging_enabled=0,
        ),
    )
    monkeypatch.setitem(sys.modules, "frappe", fake_frappe_disabled)
    assert record_audit_log(user="alice@example.com", tool_name="a2f_query_doctype") is False
    assert logs_disabled == []


# ---------------------------------------------------------------------------
# Auth & CSRF
# ---------------------------------------------------------------------------


def test_guest_rejected_with_401_and_www_authenticate(monkeypatch):
    fake_frappe, _ = _make_fake_frappe(user="Guest")
    monkeypatch.setitem(sys.modules, "frappe", fake_frappe)

    req = _make_request("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"})
    resp = transport.dispatch_http_request(req, session_store=transport.SessionStore())

    assert isinstance(resp, Response)
    assert resp.status_code == 401
    assert resp.headers["WWW-Authenticate"] == "Bearer"
    assert resp.content_type == "application/json"


def test_oauth_bearer_auth_succeeds_without_csrf_even_with_cookie(monkeypatch):
    future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    fake_frappe, _ = _make_fake_frappe(
        user="Guest",
        csrf_token="desk-secret",
        bearer_records={
            "tok-123": {"user": "buyer@example.com", "status": "Active", "expiration_time": future}
        },
    )
    monkeypatch.setitem(sys.modules, "frappe", fake_frappe)

    req = _make_request(
        "POST",
        "/mcp",
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        headers={"Authorization": "Bearer tok-123"},
        cookies={"sid": "some-browser-sid"},
    )
    resp = transport.dispatch_http_request(req, session_store=transport.SessionStore())

    assert resp.status_code == 200
    assert fake_frappe.session.user == "buyer@example.com"
    assert fake_frappe.flags.ignore_csrf is True
    assert json.loads(resp.get_data(as_text=True)) == {"jsonrpc": "2.0", "id": 1, "result": {}}


def test_invalid_or_expired_bearer_token_returns_401(monkeypatch):
    past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    fake_frappe, _ = _make_fake_frappe(
        user="Guest",
        bearer_records={
            "expired-tok": {"user": "buyer@example.com", "status": "Active", "expiration_time": past},
            "revoked-tok": {"user": "buyer@example.com", "status": "Revoked", "expiration_time": None},
        },
    )
    monkeypatch.setitem(sys.modules, "frappe", fake_frappe)

    for token in ("unknown-tok", "expired-tok", "revoked-tok"):
        req = _make_request(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={"Authorization": f"Bearer {token}"},
        )
        resp = transport.dispatch_http_request(req, session_store=transport.SessionStore())
        assert resp.status_code == 401
        assert "Bearer" in resp.headers["WWW-Authenticate"]


def test_cookie_session_preserves_csrf_enforcement(monkeypatch):
    fake_frappe, _ = _make_fake_frappe(user="alice@example.com", csrf_token="expected-csrf")
    monkeypatch.setitem(sys.modules, "frappe", fake_frappe)

    # Missing CSRF header -> rejected
    req_missing = _make_request(
        "POST",
        "/mcp",
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        cookies={"sid": "alice-sid"},
    )
    resp_missing = transport.dispatch_http_request(req_missing, session_store=transport.SessionStore())
    assert resp_missing.status_code == 400

    # Valid CSRF header -> allowed
    req_valid = _make_request(
        "POST",
        "/mcp",
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        headers={"X-Frappe-CSRF-Token": "expected-csrf"},
        cookies={"sid": "alice-sid"},
    )
    resp_valid = transport.dispatch_http_request(req_valid, session_store=transport.SessionStore())
    assert resp_valid.status_code == 200


# ---------------------------------------------------------------------------
# Transport, Renderer, Sessions & Whitelisted Fallback
# ---------------------------------------------------------------------------


def test_renderer_matching_and_raw_werkzeug_response(monkeypatch):
    assert transport.McpEndpointRenderer("mcp").can_render() is True
    assert transport.McpEndpointRenderer("/mcp/").can_render() is True
    assert transport.McpEndpointRenderer("login").can_render() is False

    fake_frappe, _ = _make_fake_frappe(user="alice@example.com")
    fake_frappe.request = _make_request(
        "POST",
        "/mcp",
        {"jsonrpc": "2.0", "id": "init-1", "method": "initialize", "params": {}},
        headers={"Authorization": "token k:s"},
    )
    monkeypatch.setitem(sys.modules, "frappe", fake_frappe)

    resp = transport.McpEndpointRenderer("mcp").render()
    assert isinstance(resp, Response)
    assert resp.content_type == "application/json"
    body = json.loads(resp.get_data(as_text=True))
    assert "message" not in body
    assert body["jsonrpc"] == "2.0"
    assert body["id"] == "init-1"
    assert "tools" in body["result"]["capabilities"]
    assert "resources" in body["result"]["capabilities"]

    # Fallback handle_rpc also returns raw Response without {"message": ...}
    fallback_resp = transport.handle_rpc()
    assert isinstance(fallback_resp, Response)
    assert "message" not in json.loads(fallback_resp.get_data(as_text=True))


def test_http_verbs_get_delete_and_session_lifecycle(monkeypatch):
    fake_frappe, _ = _make_fake_frappe(user="alice@example.com")
    monkeypatch.setitem(sys.modules, "frappe", fake_frappe)
    store = transport.SessionStore()

    # 1. Initialize creates Mcp-Session-Id
    init_req = _make_request(
        "POST",
        "/mcp",
        {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        headers={"Authorization": "token k:s"},
    )
    init_resp = transport.dispatch_http_request(init_req, session_store=store)
    assert init_resp.status_code == 200
    session_id = init_resp.headers.get(transport.SESSION_HEADER)
    assert session_id

    # 2. GET without SSE accept returns 405; with SSE returns text/event-stream
    get_405 = transport.dispatch_http_request(
        _make_request("GET", "/mcp", headers={"Authorization": "token k:s"}),
        session_store=store,
    )
    assert get_405.status_code == 405

    get_sse = transport.dispatch_http_request(
        _make_request(
            "GET",
            "/mcp",
            headers={
                "Authorization": "token k:s",
                "Accept": "text/event-stream",
                transport.SESSION_HEADER: session_id,
            },
        ),
        session_store=store,
    )
    assert get_sse.status_code == 200
    assert get_sse.content_type == "text/event-stream"

    # 3. Another user cannot use or delete Alice's session
    fake_bob, _ = _make_fake_frappe(user="bob@example.com")
    monkeypatch.setitem(sys.modules, "frappe", fake_bob)
    bob_del = transport.dispatch_http_request(
        _make_request(
            "DELETE",
            "/mcp",
            headers={"Authorization": "token k:s", transport.SESSION_HEADER: session_id},
        ),
        session_store=store,
    )
    assert bob_del.status_code == 404

    # 4. Alice deletes session cleanly; subsequent POST with old session fails with 404
    monkeypatch.setitem(sys.modules, "frappe", fake_frappe)
    alice_del = transport.dispatch_http_request(
        _make_request(
            "DELETE",
            "/mcp",
            headers={"Authorization": "token k:s", transport.SESSION_HEADER: session_id},
        ),
        session_store=store,
    )
    assert alice_del.status_code == 200

    stale_post = transport.dispatch_http_request(
        _make_request(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
            headers={"Authorization": "token k:s", transport.SESSION_HEADER: session_id},
        ),
        session_store=store,
    )
    assert stale_post.status_code == 404


def test_disabled_settings_returns_503(monkeypatch):
    fake_frappe, _ = _make_fake_frappe(
        user="alice@example.com",
        settings_doc=SimpleNamespace(enabled=0, write_gate_ttl_seconds=600),
    )
    monkeypatch.setitem(sys.modules, "frappe", fake_frappe)
    req = _make_request(
        "POST",
        "/mcp",
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        headers={"Authorization": "token k:s"},
    )
    resp = transport.dispatch_http_request(req, session_store=transport.SessionStore())
    assert resp.status_code == 503
    assert get_a2frappe_settings()["enabled"] == 0


# ---------------------------------------------------------------------------
# JSON-RPC 2.0, Tools Registry & Resources
# ---------------------------------------------------------------------------


def test_batch_and_notification_handling(monkeypatch):
    fake_frappe, _ = _make_fake_frappe(user="alice@example.com")
    monkeypatch.setitem(sys.modules, "frappe", fake_frappe)
    store = transport.SessionStore()

    # Single notification -> 202 empty
    notif_req = _make_request(
        "POST",
        "/mcp",
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        headers={"Authorization": "token k:s"},
    )
    notif_resp = transport.dispatch_http_request(notif_req, session_store=store)
    assert notif_resp.status_code == 202
    assert notif_resp.get_data(as_text=True) == ""

    # Unknown notification (no id) -> 202 empty, never raises
    unknown_notif_req = _make_request(
        "POST",
        "/mcp",
        {"jsonrpc": "2.0", "method": "unknown/notification"},
        headers={"Authorization": "token k:s"},
    )
    unknown_notif_resp = transport.dispatch_http_request(unknown_notif_req, session_store=store)
    assert unknown_notif_resp.status_code == 202
    assert unknown_notif_resp.get_data(as_text=True) == ""

    # Batch with notification + unknown notification + ping + invalid method
    batch_req = _make_request(
        "POST",
        "/mcp",
        [
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "method": "unknown/notification"},
            {"jsonrpc": "2.0", "id": 10, "method": "ping"},
            {"jsonrpc": "2.0", "id": 11, "method": "does/not/exist"},
        ],
        headers={"Authorization": "token k:s"},
    )
    batch_resp = transport.dispatch_http_request(batch_req, session_store=store)
    assert batch_resp.status_code == 200
    items = json.loads(batch_resp.get_data(as_text=True))
    assert len(items) == 2
    assert items[0] == {"jsonrpc": "2.0", "id": 10, "result": {}}
    assert items[1]["id"] == 11
    assert items[1]["error"]["code"] == server.METHOD_NOT_FOUND

    # Invalid JSON -> -32700 Parse error
    bad_json = _make_request("POST", "/mcp", "{not json", headers={"Authorization": "token k:s"})
    bad_resp = transport.dispatch_http_request(bad_json, session_store=store)
    assert bad_resp.status_code == 400
    assert json.loads(bad_resp.get_data(as_text=True))["error"]["code"] == server.PARSE_ERROR


def test_dynamic_tools_loading_and_meta_preservation(monkeypatch):
    mcp_srv = server.McpServer()

    # Real merged workflows.registry exposes the core + flagship tools
    res_real = mcp_srv.handle_payload(
        {"jsonrpc": "2.0", "id": 0, "method": "tools/list"}, user="alice@example.com"
    )
    assert len(res_real["result"]["tools"]) >= 8

    # Graceful fallback when workflows.registry cannot be imported
    monkeypatch.setitem(sys.modules, "a2frappe.a2frappe.workflows.registry", None)
    res_empty = mcp_srv.handle_payload(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, user="alice@example.com"
    )
    assert res_empty == {"jsonrpc": "2.0", "id": 1, "result": {"tools": []}}

    # Dynamic import from a2frappe.a2frappe.workflows.registry
    sample_tools = [
        {
            "name": "a2f_open_workspace",
            "title": "ERPNext Workspace",
            "description": "Open workspace",
            "inputSchema": {"type": "object", "properties": {}},
            "meta": {
                "ui": {"resourceUri": "ui://a2frappe/surface.html"},
                "com.google.antigravity/ui": {
                    "entrypoints": [
                        {"type": "aux_pane", "title": "ERPNext Workspace"},
                        {"type": "global", "title": "ERPNext"},
                    ]
                },
            },
            "handler": lambda args, user: {
                "content": [{"type": "text", "text": f"Hello {user}"}],
                "structuredContent": {"surfaceId": "main", "args": args},
            },
        },
        {
            "name": "a2f_commit_action",
            "description": "Commit write-gate token",
            "inputSchema": {"type": "object", "properties": {"token": {"type": "string"}}},
            "_meta": {"ui": {"visibility": ["app"]}},
            "handler": lambda args, user: {"ok": True, "doctype": "Purchase Invoice", "docname": "PI-1"},
        },
    ]

    fake_registry = ModuleType("a2frappe.a2frappe.workflows.registry")
    fake_registry.get_tools = lambda: sample_tools
    monkeypatch.setitem(sys.modules, "a2frappe.a2frappe.workflows.registry", fake_registry)

    listed = mcp_srv.handle_payload(
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, user="alice@example.com"
    )
    tools = listed["result"]["tools"]
    assert [t["name"] for t in tools] == ["a2f_open_workspace", "a2f_commit_action"]
    assert tools[0]["_meta"] == sample_tools[0]["meta"]
    assert tools[1]["_meta"] == {"ui": {"visibility": ["app"]}}
    assert "handler" not in tools[0]

    # tools/call invokes handler and logs audit entry
    fake_frappe, logs = _make_fake_frappe(user="alice@example.com")
    monkeypatch.setitem(sys.modules, "frappe", fake_frappe)

    call_res = mcp_srv.handle_payload(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "a2f_open_workspace", "arguments": {"tab": "inbox"}},
        },
        user="alice@example.com",
    )
    assert call_res["result"]["content"] == [{"type": "text", "text": "Hello alice@example.com"}]
    assert call_res["result"]["structuredContent"] == {"surfaceId": "main", "args": {"tab": "inbox"}}
    assert len(logs) == 1
    assert logs[0]["payload"]["tool_name"] == "a2f_open_workspace"
    assert logs[0]["payload"]["status"] == "success"

    # Unknown tool -> -32602 + error audit log
    unknown_res = mcp_srv.handle_payload(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "a2f_nonexistent"},
        },
        user="alice@example.com",
    )
    assert unknown_res["error"]["code"] == server.INVALID_PARAMS
    assert logs[-1]["payload"]["status"] == "error"

    # PermissionError in handler -> isError=True + denied audit log
    def _deny_handler(args, user):
        raise PermissionError("No read access to Payroll Entry")

    sample_tools.append(
        {
            "name": "a2f_denied_tool",
            "description": "Test denial",
            "inputSchema": {"type": "object", "properties": {}},
            "handler": _deny_handler,
        }
    )
    denied_res = mcp_srv.handle_payload(
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "a2f_denied_tool", "arguments": {"doctype": "Payroll Entry"}},
        },
        user="alice@example.com",
    )
    assert denied_res["result"]["isError"] is True
    assert "Permission denied" in denied_res["result"]["content"][0]["text"]
    assert logs[-1]["payload"]["status"] == "denied"
    assert logs[-1]["payload"]["doctype_name"] == "Payroll Entry"


def test_resources_list_and_read_overrides(monkeypatch, tmp_path):
    mcp_srv = server.McpServer()

    listed = mcp_srv.handle_payload(
        {"jsonrpc": "2.0", "id": 1, "method": "resources/list"}, user="alice@example.com"
    )
    res_entry = listed["result"]["resources"][0]
    assert res_entry["uri"] == "ui://a2frappe/surface.html"
    assert res_entry["mimeType"] == "text/html;profile=mcp-app"
    assert res_entry["_meta"] == {
        "ui": {
            "prefersBorder": False,
            "csp": {
                "connectDomains": [],
                "resourceDomains": [],
                "frameDomains": [],
                "baseUriDomains": [],
            },
        }
    }

    monkeypatch.delenv("A2FRAPPE_APP_HTML", raising=False)
    monkeypatch.delitem(sys.modules, "frappe", raising=False)

    # When built bundle exists on disk, resources/read serves it under 10 MiB
    default_surface = resources._default_surface_html_path()
    if default_surface.is_file():
        built_read = mcp_srv.handle_payload(
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "resources/read",
                "params": {"uri": "ui://a2frappe/surface.html"},
            },
            user="alice@example.com",
        )
        built_content = built_read["result"]["contents"][0]
        assert built_content["mimeType"] == "text/html;profile=mcp-app"
        assert len(built_content["text"].encode("utf-8")) < resources.MAX_RESOURCE_BYTES
        assert "<title>" in built_content["text"]

    # Unbuilt bundle -> clean placeholder HTML
    monkeypatch.setattr(resources, "_default_surface_html_path", lambda: tmp_path / "missing-surface.html")
    placeholder_read = mcp_srv.handle_payload(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "resources/read",
            "params": {"uri": "ui://a2frappe/surface.html"},
        },
        user="alice@example.com",
    )
    content = placeholder_read["result"]["contents"][0]
    assert content["mimeType"] == "text/html;profile=mcp-app"
    assert "A2Frappe UI bundle not built yet" in content["text"]
    assert content["_meta"]["ui"]["prefersBorder"] is False

    # Site config override
    dev_file = tmp_path / "dev-surface.html"
    dev_file.write_text("<html><body>dev-site-config</body></html>", encoding="utf-8")
    fake_frappe, _ = _make_fake_frappe(
        user="alice@example.com", site_conf={"a2frappe_dev_surface_html": str(dev_file)}
    )
    monkeypatch.setitem(sys.modules, "frappe", fake_frappe)
    site_read = mcp_srv.handle_payload(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "resources/read",
            "params": {"uri": "ui://a2frappe/surface.html"},
        },
        user="alice@example.com",
    )
    assert "dev-site-config" in site_read["result"]["contents"][0]["text"]

    # Env override takes highest precedence
    env_file = tmp_path / "env-surface.html"
    env_file.write_text("<html><body>env-override</body></html>", encoding="utf-8")
    monkeypatch.setenv("A2FRAPPE_APP_HTML", str(env_file))
    env_read = mcp_srv.handle_payload(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "resources/read",
            "params": {"uri": "ui://a2frappe/surface.html"},
        },
        user="alice@example.com",
    )
    assert "env-override" in env_read["result"]["contents"][0]["text"]

    # Unknown URI -> -32002
    unknown_read = mcp_srv.handle_payload(
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "resources/read",
            "params": {"uri": "ui://a2frappe/missing.html"},
        },
        user="alice@example.com",
    )
    assert unknown_read["error"]["code"] == server.RESOURCE_NOT_FOUND

    # > 10 MiB bundle rejected
    oversized = tmp_path / "oversized.html"
    oversized.write_bytes(b"x" * (resources.MAX_RESOURCE_BYTES + 1))
    monkeypatch.setenv("A2FRAPPE_APP_HTML", str(oversized))
    with pytest.raises(ValueError):
        resources.load_surface_html()
