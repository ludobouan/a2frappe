"""Live workflow E2E tests (Document Inbox, Manufacturing Backflush, Permission Bouncer)."""

from __future__ import annotations

import uuid

import pytest

from tests.integration.conftest import (
    extract_tool_result,
    extract_write_gate_token,
    rpc_call,
)

pytestmark = pytest.mark.integration


def _call_tool(
    name: str,
    arguments: dict,
    token: str,
    rpc_id: int = 100,
) -> dict:
    resp = rpc_call(
        "tools/call",
        params={"name": name, "arguments": arguments},
        rpc_id=rpc_id,
        token=token,
    )
    return extract_tool_result(resp)


def test_document_inbox_e2e_creates_draft_pi_and_blocks_token_replay(bearer_token: str) -> None:
    bill_no = f"APEX-INV-{uuid.uuid4().hex[:8].upper()}"
    prep_result = _call_tool(
        "a2f_inbox_analyze_invoice",
        {
            "supplier_name": "Apex Electronics Ltd",
            "bill_no": bill_no,
            "bill_date": "2026-11-28",
            "currency": "USD",
            "items": [
                {
                    "description": "Aluminum Plate",
                    "item_code": "RM-Aluminum-Plate",
                    "qty": 10,
                    "rate": 12.0,
                },
                {
                    "description": "M3 Screw",
                    "item_code": "RM-M3-Screw",
                    "qty": 50,
                    "rate": 0.5,
                },
            ],
        },
        token=bearer_token,
        rpc_id=101,
    )
    assert not prep_result.get("isError"), f"Prepare failed: {prep_result}"
    structured = prep_result.get("structuredContent")
    assert structured, "Expected A2UI Reconciliation Card structuredContent"

    token = extract_write_gate_token(structured)
    assert token, f"Missing writeGateToken in Document Inbox surface: {structured}"

    commit_result = _call_tool(
        "a2f_commit_action",
        {"token": token, "overrides": {}},
        token=bearer_token,
        rpc_id=102,
    )
    assert not commit_result.get("isError"), f"Commit failed: {commit_result}"
    commit_structured = commit_result.get("structuredContent", {})
    assert commit_structured.get("doctype") == "Purchase Invoice" or "Purchase Invoice" in str(commit_result)
    if "docstatus" in commit_structured:
        assert commit_structured["docstatus"] == 0, "Expected Draft Purchase Invoice (docstatus=0)"
    assert commit_structured.get("docname") or "PINV" in str(commit_result) or "ACC-PINV" in str(commit_result)

    # Single-use write-gate token replay MUST fail
    replay_resp = rpc_call(
        "tools/call",
        params={"name": "a2f_commit_action", "arguments": {"token": token, "overrides": {}}},
        rpc_id=103,
        token=bearer_token,
    )
    assert replay_resp.status == 200
    payload = replay_resp.json_data
    replay_failed = (
        "error" in payload
        or payload.get("result", {}).get("isError") is True
        or payload.get("result", {}).get("structuredContent", {}).get("ok") is False
    )
    assert replay_failed, f"Single-use token replay unexpectedly succeeded: {payload}"


def test_manufacturing_backflush_e2e_creates_stock_entry(bearer_token: str) -> None:
    query_result = _call_tool(
        "a2f_query_doctype",
        {
            "doctype": "Work Order",
            "filters": {"production_item": "FG-Widget-A", "status": "In Process"},
            "limit": 1,
        },
        token=bearer_token,
        rpc_id=201,
    )
    assert not query_result.get("isError"), f"Work Order query failed: {query_result}"

    # Extract seeded Work Order name from structuredContent
    wo_text = str(query_result)
    assert "FG-Widget-A" in wo_text

    prep_result = _call_tool(
        "a2f_mfg_prepare_completion",
        {
            "item_code": "FG-Widget-A",
            "fg_completed_qty": 5,
            "scrap_items": [
                {"item_code": "RM-Aluminum-Plate", "qty": 1},
            ],
        },
        token=bearer_token,
        rpc_id=202,
    )
    assert not prep_result.get("isError"), f"Manufacturing prepare failed: {prep_result}"
    structured = prep_result.get("structuredContent")
    token = extract_write_gate_token(structured)
    assert token, f"Missing writeGateToken in Backflush surface: {structured}"

    commit_result = _call_tool(
        "a2f_commit_action",
        {"token": token, "overrides": {}},
        token=bearer_token,
        rpc_id=203,
    )
    assert not commit_result.get("isError"), f"Manufacturing commit failed: {commit_result}"
    commit_structured = commit_result.get("structuredContent", {})
    assert commit_structured.get("doctype") == "Stock Entry" or "Stock Entry" in str(commit_result)
    assert commit_structured.get("docname") or "MAT-STE" in str(commit_result)


def test_restricted_user_permission_and_cross_user_token_rejection(
    bearer_token: str,
    restricted_bearer_token: str,
) -> None:
    # 1. Restricted Stock/Purchase User cannot query sensitive User / Settings DocTypes
    denied_resp = rpc_call(
        "tools/call",
        params={
            "name": "a2f_query_doctype",
            "arguments": {"doctype": "User", "fields": ["name", "email", "api_secret"], "limit": 5},
        },
        rpc_id=301,
        token=restricted_bearer_token,
    )
    assert denied_resp.status == 200
    denied_payload = denied_resp.json_data
    is_denied = (
        "error" in denied_payload
        or denied_payload.get("result", {}).get("isError") is True
        or "permission" in str(denied_payload).lower()
    )
    assert is_denied, f"Restricted user unexpectedly read User DocType: {denied_payload}"

    # 2. Cross-user write-gate token theft attempt MUST fail
    prep_result = _call_tool(
        "a2f_inbox_analyze_invoice",
        {
            "supplier_name": "Apex Electronics Ltd",
            "bill_no": f"CROSS-{uuid.uuid4().hex[:6]}",
            "items": [{"item_code": "RM-M3-Screw", "qty": 5, "rate": 0.5}],
        },
        token=bearer_token,
        rpc_id=302,
    )
    admin_token = extract_write_gate_token(prep_result.get("structuredContent"))
    assert admin_token

    theft_resp = rpc_call(
        "tools/call",
        params={"name": "a2f_commit_action", "arguments": {"token": admin_token, "overrides": {}}},
        rpc_id=303,
        token=restricted_bearer_token,
    )
    assert theft_resp.status == 200
    theft_payload = theft_resp.json_data
    theft_blocked = (
        "error" in theft_payload
        or theft_payload.get("result", {}).get("isError") is True
        or theft_payload.get("result", {}).get("structuredContent", {}).get("ok") is False
    )
    assert theft_blocked, f"Cross-user write-gate token commit unexpectedly succeeded: {theft_payload}"
