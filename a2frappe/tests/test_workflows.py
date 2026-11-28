"""Standalone unit tests for workflows registry, core tools, Document Inbox, and Mfg Backflush."""

from __future__ import annotations

import sys
import types
from dataclasses import dataclass
from typing import Any

from a2frappe.tests import pytest

from a2frappe.a2frappe.bouncer import a2ui_validator, schema_bouncer, write_gate
from a2frappe.a2frappe.workflows import core_tools, document_inbox, mfg_backflush, registry


@dataclass
class _Field:
    fieldname: str
    fieldtype: str = "Data"
    label: str = ""
    options: str | None = None
    permlevel: int = 0
    hidden: int = 0
    reqd: int = 0
    read_only: int = 0


class _Meta:
    def __init__(self, fields: list[_Field], permitted: list[str], title_field: str | None = None) -> None:
        self.fields = fields
        self._permitted = permitted
        self.title_field = title_field

    def get_permitted_fieldnames(self, permission_type: str = "read", user: str | None = None, parenttype: str | None = None) -> list[str]:
        return list(self._permitted)

    def get_permlevel_access(self, permission_type: str = "read", user: str | None = None, parenttype: str | None = None) -> list[int]:
        return [0]


class _Doc:
    def __init__(self, data: dict[str, Any]) -> None:
        for k, v in data.items():
            setattr(self, k, v)
        self._data = data
        self.docstatus = data.get("docstatus", 0)

    def as_dict(self) -> dict[str, Any]:
        return dict(self._data)

    def insert(self) -> None:
        self.name = self._data.get("name") or f"NEW-{self._data.get('doctype', 'DOC').upper()}-001"
        self._data["name"] = self.name


@pytest.fixture
def erp_env(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    write_gate.reset_memory_store()
    fr = types.ModuleType("frappe")
    fr.session = types.SimpleNamespace(user="planner@example.com")
    fr.PermissionError = type("PermissionError", (PermissionError,), {})
    fr.defaults = types.SimpleNamespace(get_user_default=lambda key: "Demo Mfg Ltd" if key == "Company" else None)

    created_docs: list[_Doc] = []

    perms = {
        ("planner@example.com", dt, pt): True
        for dt in (
            "Purchase Invoice",
            "Purchase Order",
            "Supplier",
            "Item",
            "Work Order",
            "BOM",
            "Bin",
            "Stock Entry",
            "Company",
        )
        for pt in ("read", "create", "write", "select")
    }
    perms[("planner@example.com", "Stock Entry", "submit")] = True
    perms[("restricted@example.com", "Supplier", "read")] = True

    metas = {
        "Purchase Invoice": _Meta(
            [_Field("supplier", "Link", options="Supplier"), _Field("bill_no"), _Field("currency"), _Field("items", "Table", options="Purchase Invoice Item")],
            ["supplier", "bill_no", "bill_date", "due_date", "currency", "company", "items"],
        ),
        "Purchase Invoice Item": _Meta(
            [_Field("item_code"), _Field("qty", "Float"), _Field("rate", "Currency"), _Field("uom"), _Field("purchase_order"), _Field("po_detail")],
            ["item_code", "qty", "rate", "uom", "purchase_order", "po_detail"],
        ),
        "Supplier": _Meta([_Field("supplier_name")], ["supplier_name"], title_field="supplier_name"),
        "Item": _Meta([_Field("item_name"), _Field("stock_uom")], ["item_name", "stock_uom"], title_field="item_name"),
        "Purchase Order": _Meta([_Field("supplier"), _Field("grand_total")], ["supplier", "grand_total", "currency", "items"]),
        "Work Order": _Meta([_Field("production_item"), _Field("qty", "Float"), _Field("status")], ["production_item", "qty", "produced_qty", "bom_no", "status"]),
        "Stock Entry": _Meta(
            [_Field("stock_entry_type"), _Field("work_order"), _Field("fg_completed_qty", "Float"), _Field("items", "Table", options="Stock Entry Detail")],
            ["stock_entry_type", "purpose", "work_order", "from_bom", "bom_no", "fg_completed_qty", "from_warehouse", "to_warehouse", "company", "items"],
        ),
        "Stock Entry Detail": _Meta(
            [_Field("item_code"), _Field("s_warehouse"), _Field("t_warehouse"), _Field("qty", "Float"), _Field("is_scrap_item", "Check"), _Field("is_finished_item", "Check")],
            ["item_code", "s_warehouse", "t_warehouse", "qty", "basic_rate", "uom", "is_scrap_item", "is_finished_item"],
        ),
    }

    lists: dict[str, list[dict[str, Any]]] = {
        "Supplier": [
            {"name": "SUP-APEX", "supplier_name": "Apex Electronics Ltd"},
            {"name": "SUP-BETA", "supplier_name": "Beta Fasteners"},
        ],
        "Item": [
            {"name": "RM-ALUMINUM-PLATE", "item_name": "Aluminum Plate 2mm", "stock_uom": "Nos"},
            {"name": "RM-M3-SCREW", "item_name": "M3 Steel Screw", "stock_uom": "Nos"},
            {"name": "FG-WIDGET-A", "item_name": "Finished Widget A", "stock_uom": "Nos"},
        ],
        "Purchase Order": [
            {"name": "PUR-ORD-2026-0001", "grand_total": 1000.0, "currency": "USD"},
        ],
        "Purchase Invoice": [
            {"name": "ACC-PINV-OLD-1", "supplier": "SUP-APEX", "bill_no": "INV-DUP-01"},
        ],
        "Work Order": [
            {"name": "WO-2026-0012", "production_item": "FG-WIDGET-A", "status": "In Process", "docstatus": 1},
        ],
        "Stock Entry": [],
        "Bin": [
            {"item_code": "RM-ALUMINUM-PLATE", "warehouse": "Work In Progress - DML", "actual_qty": 100.0, "reserved_qty": 10.0},
            {"item_code": "RM-M3-SCREW", "warehouse": "Work In Progress - DML", "actual_qty": 150.0, "reserved_qty": 0.0},
        ],
    }

    docs_by_key: dict[tuple[str, str], _Doc] = {
        ("Purchase Order", "PUR-ORD-2026-0001"): _Doc(
            {
                "name": "PUR-ORD-2026-0001",
                "supplier": "SUP-APEX",
                "items": [
                    {"name": "POI-1", "item_code": "RM-ALUMINUM-PLATE", "qty": 10.0, "rate": 50.0},
                    {"name": "POI-2", "item_code": "RM-M3-SCREW", "qty": 100.0, "rate": 0.5},
                ],
            }
        ),
        ("Work Order", "WO-2026-0012"): _Doc(
            {
                "name": "WO-2026-0012",
                "status": "In Process",
                "qty": 50.0,
                "produced_qty": 0.0,
                "production_item": "FG-WIDGET-A",
                "bom_no": "BOM-FG-WIDGET-A-001",
                "fg_warehouse": "Finished Goods - DML",
                "wip_warehouse": "Work In Progress - DML",
                "source_warehouse": "Stores - DML",
                "company": "Demo Mfg Ltd",
            }
        ),
        ("BOM", "BOM-FG-WIDGET-A-001"): _Doc(
            {
                "name": "BOM-FG-WIDGET-A-001",
                "quantity": 1.0,
                "items": [
                    {"item_code": "RM-ALUMINUM-PLATE", "item_name": "Aluminum Plate 2mm", "qty": 1.0, "stock_uom": "Nos", "rate": 50.0},
                    {"item_code": "RM-M3-SCREW", "item_name": "M3 Steel Screw", "qty": 4.0, "stock_uom": "Nos", "rate": 0.5},
                ],
            }
        ),
    }

    def get_list(doctype: str, **kwargs: Any) -> list[dict[str, Any]]:
        rows = list(lists.get(doctype, []))
        flt = kwargs.get("filters") or {}
        if isinstance(flt, dict):
            for k, v in flt.items():
                if isinstance(v, list) and len(v) == 2:
                    op, target = v
                    if op == "!=":
                        rows = [r for r in rows if r.get(k) != target]
                    elif op == "in" and isinstance(target, (list, tuple, set)):
                        rows = [r for r in rows if r.get(k) in target]
                else:
                    rows = [r for r in rows if k not in r or r.get(k) == v]
        return rows[: int(kwargs.get("limit_page_length") or 20)]

    def get_doc(arg1: Any, arg2: Any = None) -> _Doc:
        if isinstance(arg1, dict):
            d = _Doc(arg1)
            created_docs.append(d)
            return d
        return docs_by_key[(arg1, arg2)]

    fr.has_permission = lambda dt, ptype="read", doc=None, user=None: bool(
        perms.get((user or fr.session.user, dt, ptype), False)
    )
    fr.get_meta = lambda dt: metas[dt]
    fr.get_list = get_list
    fr.get_doc = get_doc
    fr.db = types.SimpleNamespace(get_single_value=lambda dt, fn: 600 if fn == "write_gate_ttl_seconds" else 0)
    fr.cache = None

    monkeypatch.setitem(sys.modules, "frappe", fr)
    for mod in (schema_bouncer, write_gate, core_tools, document_inbox, mfg_backflush):
        monkeypatch.setattr(mod, "frappe", fr)
    return {"fr": fr, "created_docs": created_docs, "lists": lists}


def test_registry_exposes_expected_tools_and_meta() -> None:
    tools = registry.get_tools()
    by_name = {t["name"]: t for t in tools}

    expected = {
        "a2f_open_workspace",
        "a2f_query_doctype",
        "a2f_render_surface",
        "a2f_inbox_analyze_invoice",
        "a2f_mfg_prepare_completion",
        "a2f_commit_action",
        "a2f_fetch_record_detail",
        "a2f_resolve_link",
    }
    assert set(by_name.keys()) == expected

    open_ws = by_name["a2f_open_workspace"]
    assert open_ws["inputSchema"].get("required") is None
    assert open_ws["meta"]["ui"]["resourceUri"] == "ui://a2frappe/surface.html"
    ep_types = {ep["type"] for ep in open_ws["meta"]["com.google.antigravity/ui"]["entrypoints"]}
    assert ep_types == {"aux_pane", "global"}

    for app_only in ("a2f_commit_action", "a2f_fetch_record_detail", "a2f_resolve_link"):
        assert by_name[app_only]["meta"]["ui"]["visibility"] == ["app"]


def test_open_workspace_with_empty_args(erp_env: dict[str, Any]) -> None:
    res = core_tools.open_workspace({}, user="planner@example.com")
    surface = res["structuredContent"]["surface"]
    assert surface[0]["version"] == a2ui_validator.A2UI_VERSION
    assert surface[0]["createSurface"]["surfaceId"] == "workspace-home"


def test_document_inbox_fuzzy_match_duplicate_check_and_commit(erp_env: dict[str, Any]) -> None:
    res = document_inbox.analyze_invoice(
        {
            "supplier_name": "Apex Electronics",
            "bill_no": "INV-DUP-01",
            "bill_date": "2026-11-28",
            "currency": "USD",
            "items": [
                {"description": "Aluminum Plate 2mm", "qty": 10, "rate": 55.0},
                {"item_code": "RM-M3-SCREW", "qty": 100, "rate": 0.5},
            ],
        },
        user="planner@example.com",
    )
    sc = res["structuredContent"]
    assert sc["matchedSupplier"] == "SUP-APEX"
    assert sc["matchedPurchaseOrder"] == "PUR-ORD-2026-0001"
    assert sc["duplicateBills"] == ["ACC-PINV-OLD-1"]

    components = sc["surface"][1]["updateComponents"]["components"]
    comp_types = {c["component"] for c in components}
    assert {"ErpStatusBanner", "ErpMatchRow", "ErpDiffView", "ErpKpiCard", "ErpActionBar"} <= comp_types

    banner = next(c for c in components if c["component"] == "ErpStatusBanner")
    assert banner["severity"] == "danger"

    token = sc["writeGateToken"]
    commit_res = core_tools.commit_action({"token": token}, user="planner@example.com")
    assert commit_res["structuredContent"]["ok"] is True
    assert commit_res["structuredContent"]["doctype"] == "Purchase Invoice"
    assert commit_res["structuredContent"]["docstatus"] == 0


def test_mfg_backflush_nl_overrides_and_shortage_detection(erp_env: dict[str, Any]) -> None:
    res = mfg_backflush.prepare_completion(
        {
            "instruction": "Completed 45 units on WO-2026-0012, scrapped 2 units of aluminum, used 5 extra screws"
        },
        user="planner@example.com",
    )
    sc = res["structuredContent"]
    assert sc["workOrder"] == "WO-2026-0012"
    # 45 * 4 screws + 5 extra = 185, while Bin only has 150 -> shortage of 35
    assert any("RM-M3-SCREW" in s for s in sc["shortages"])

    data = sc["surface"][2]["updateDataModel"]["value"]
    assert data["kpis"]["completedQty"] == 45.0
    assert data["kpis"]["pendingQty"] == 5.0
    screw_row = next(r for r in data["items"] if r["item_code"] == "RM-M3-SCREW" and r["is_scrap_item"] == 0)
    assert screw_row["qty"] == 185.0
    screw_var = next(v for v in data["variances"] if "RM-M3-SCREW" in v["field"])
    assert "BOM 180" in screw_var["before"]
    assert "Shortage 35" in screw_var["after"]

    scrap_row = next(r for r in data["items"] if r["is_scrap_item"] == 1)
    assert scrap_row["item_code"] == "RM-ALUMINUM-PLATE"
    assert scrap_row["qty"] == 2.0

    token = sc["writeGateToken"]
    commit_res = core_tools.commit_action({"token": token}, user="planner@example.com")
    assert commit_res["structuredContent"]["ok"] is True
    assert commit_res["structuredContent"]["doctype"] == "Stock Entry"
    assert commit_res["structuredContent"]["docstatus"] == 0


def test_query_doctype_and_restricted_user(erp_env: dict[str, Any]) -> None:
    res = core_tools.query_doctype({"doctype": "Work Order"}, user="planner@example.com")
    assert res["structuredContent"]["count"] == 1

    with pytest.raises(PermissionError):
        core_tools.query_doctype({"doctype": "Work Order"}, user="restricted@example.com")


def test_render_surface_fetch_detail_pagination_and_resolve_link(erp_env: dict[str, Any]) -> None:
    rendered = core_tools.render_surface(
        {
            "surfaceId": "custom-1",
            "components": [{"id": "txt", "component": "Text", "text": "Hello ERP"}],
            "dataModel": {"k": 1},
        },
        user="planner@example.com",
    )
    assert rendered["structuredContent"]["surfaceId"] == "custom-1"

    detail = core_tools.fetch_record_detail(
        {"doctype": "Purchase Order", "docname": "PUR-ORD-2026-0001", "child_field": "items", "offset": 1, "limit": 1},
        user="planner@example.com",
    )
    assert detail["structuredContent"]["pagination"] == {
        "child_field": "items",
        "offset": 1,
        "limit": 1,
        "total_rows": 2,
        "has_more": False,
    }
    assert len(detail["structuredContent"]["record"]["items"]) == 1

    links = core_tools.resolve_link({"doctype": "Supplier", "txt": "Apex"}, user="restricted@example.com")
    assert any(opt["value"] == "SUP-APEX" for opt in links["structuredContent"]["options"])


def test_document_inbox_raw_text_fallback(erp_env: dict[str, Any]) -> None:
    raw = """
    Supplier: Apex Electronics Ltd
    Invoice No: INV-2026-888
    Date: 2026-11-28
    - Aluminum Plate 2mm x 5 @ 48.00
    """
    res = document_inbox.analyze_invoice({"raw_text": raw}, user="planner@example.com")
    sc = res["structuredContent"]
    assert sc["matchedSupplier"] == "SUP-APEX"
    assert sc["duplicateBills"] == []
    assert sc["writeGateToken"]


def test_mfg_backflush_by_item_code_and_fg_completed_qty(erp_env: dict[str, Any]) -> None:
    res = mfg_backflush.prepare_completion(
        {
            "item_code": "FG-WIDGET-A",
            "fg_completed_qty": 5,
            "scrap_items": [{"item_code": "RM-ALUMINUM-PLATE", "qty": 1}],
        },
        user="planner@example.com",
    )
    sc = res["structuredContent"]
    assert sc["workOrder"] == "WO-2026-0012"
    assert sc["writeGateToken"]
    data = sc["surface"][2]["updateDataModel"]["value"]
    assert data["kpis"]["completedQty"] == 5.0
    assert any(r["item_code"] == "RM-ALUMINUM-PLATE" and r["is_scrap_item"] == 1 for r in data["items"])

