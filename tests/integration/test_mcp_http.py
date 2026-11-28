"""Live Streamable HTTP JSON-RPC protocol tests against http://localhost:8080/mcp."""

from __future__ import annotations

import re

import pytest

from tests.integration.conftest import (
    MCP_URL,
    extract_tool_result,
    http_request,
    rpc_call,
)

pytestmark = pytest.mark.integration

EXTERNAL_REF_RE = re.compile(
    r"""(?:<script[^>]+src=|<link[^>]+href=)["']https?://""",
    re.IGNORECASE,
)


def test_guest_unauthenticated_post_returns_401(live_server: str) -> None:
    resp = rpc_call("ping", params={}, rpc_id=1, token=None)
    assert resp.status == 401, f"Expected 401 for Guest, got {resp.status}: {resp.text}"
    www_auth = resp.headers.get("www-authenticate", "")
    assert "bearer" in www_auth.lower(), f"Expected WWW-Authenticate: Bearer, got {www_auth!r}"


def test_bearer_initialize_raw_jsonrpc_and_no_csrf_400(bearer_token: str) -> None:
    resp = rpc_call(
        "initialize",
        params={
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "a2frappe-pytest", "version": "0.1.0"},
        },
        rpc_id="init-1",
        token=bearer_token,
    )
    assert resp.status == 200, f"Unexpected status {resp.status} (CSRF 400?): {resp.text}"
    assert isinstance(resp.json_data, dict)
    assert "message" not in resp.json_data, "Frappe {'message': ...} wrapper leaked into JSON-RPC"
    assert resp.json_data.get("jsonrpc") == "2.0"
    assert resp.json_data.get("id") == "init-1"
    result = resp.json_data["result"]
    assert "capabilities" in result
    assert "tools" in result["capabilities"]
    assert "resources" in result["capabilities"]


def test_batch_jsonrpc_returns_raw_array(bearer_token: str) -> None:
    batch = [
        {"jsonrpc": "2.0", "id": 10, "method": "ping", "params": {}},
        {"jsonrpc": "2.0", "id": 11, "method": "tools/list", "params": {}},
    ]
    resp = http_request("POST", MCP_URL, json_body=batch, token=bearer_token)
    assert resp.status == 200, f"Batch failed: {resp.status} {resp.text}"
    assert isinstance(resp.json_data, list), f"Expected JSON array, got: {resp.text}"
    assert len(resp.json_data) == 2
    assert {item["id"] for item in resp.json_data} == {10, 11}
    assert all(item.get("jsonrpc") == "2.0" for item in resp.json_data)


def test_tools_list_contracts_and_antigravity_entrypoints(bearer_token: str) -> None:
    resp = rpc_call("tools/list", params={}, rpc_id=2, token=bearer_token)
    result = extract_tool_result(resp)
    tools = {t["name"]: t for t in result["tools"]}

    for expected in (
        "a2f_open_workspace",
        "a2f_query_doctype",
        "a2f_render_surface",
        "a2f_inbox_analyze_invoice",
        "a2f_mfg_prepare_completion",
    ):
        assert expected in tools, f"Missing tool {expected} in tools/list"

    workspace = tools["a2f_open_workspace"]
    meta = workspace.get("_meta", {})
    assert meta.get("ui", {}).get("resourceUri") == "ui://a2frappe/surface.html"
    assert "com.google.antigravity/ui" in meta
    assert meta["com.google.antigravity/ui"].get("entrypoints")

    for app_only in ("a2f_commit_action", "a2f_fetch_record_detail", "a2f_resolve_link"):
        if app_only in tools:
            assert tools[app_only].get("_meta", {}).get("ui", {}).get("visibility") == ["app"]


def test_open_workspace_accepts_empty_arguments(bearer_token: str) -> None:
    resp = rpc_call(
        "tools/call",
        params={"name": "a2f_open_workspace", "arguments": {}},
        rpc_id=3,
        token=bearer_token,
    )
    result = extract_tool_result(resp)
    assert result.get("content"), "Expected non-empty content summary"
    assert result.get("structuredContent"), "Expected A2UI structuredContent"


def test_resources_list_and_read_mcp_app_html_and_csp(bearer_token: str) -> None:
    list_resp = rpc_call("resources/list", params={}, rpc_id=4, token=bearer_token)
    list_result = extract_tool_result(list_resp)
    uris = {r["uri"]: r for r in list_result["resources"]}
    assert "ui://a2frappe/surface.html" in uris
    assert uris["ui://a2frappe/surface.html"]["mimeType"] == "text/html;profile=mcp-app"

    read_resp = rpc_call(
        "resources/read",
        params={"uri": "ui://a2frappe/surface.html"},
        rpc_id=5,
        token=bearer_token,
    )
    read_result = extract_tool_result(read_resp)
    contents = read_result["contents"]
    assert len(contents) >= 1
    item = contents[0]
    assert item["uri"] == "ui://a2frappe/surface.html"
    assert item["mimeType"] == "text/html;profile=mcp-app"
    html = item["text"]
    assert len(html.encode("utf-8")) < 10 * 1024 * 1024
    assert not EXTERNAL_REF_RE.search(html), "Found forbidden external script/link reference in surface.html"
