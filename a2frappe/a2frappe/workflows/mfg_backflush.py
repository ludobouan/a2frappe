"""Workflow 2: Manufacturing Completion & BOM Backflush -> Write-Gated Manufacture Stock Entry."""

from __future__ import annotations

import re
import sys
from typing import Any

from a2frappe.a2frappe.bouncer import a2ui_validator, schema_bouncer, write_gate
from a2frappe.a2frappe.workflows.core_tools import tool_response

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - standalone unit test fallback
    frappe = None  # type: ignore[assignment]


_NL_WO_RE = re.compile(r"\b(MFG-WO-[A-Za-z0-9\-]+|WO-[A-Za-z0-9\-]+)\b", re.IGNORECASE)
_NL_COMPLETED_RE = re.compile(r"completed?\s+(\d+(?:\.\d+)?)", re.IGNORECASE)
_NL_SCRAP_RE = re.compile(r"scrapped?\s+(\d+(?:\.\d+)?)\s*(?:units?\s+of\s+)?([A-Za-z0-9\-_ ]+?)(?:,|and|$)", re.IGNORECASE)
_NL_EXTRA_RE = re.compile(r"(?:used\s+)?(\d+(?:\.\d+)?)\s+extra\s+([A-Za-z0-9\-_ ]+?)(?:,|and|$)", re.IGNORECASE)


def _get_frappe() -> Any:
    if frappe is not None:
        return frappe
    mod = sys.modules.get("frappe")
    if mod is None:
        raise RuntimeError("Frappe framework is not initialized")
    return mod


def _row_to_dict(row: Any) -> dict[str, Any]:
    if isinstance(row, dict):
        return dict(row)
    if hasattr(row, "as_dict"):
        return dict(row.as_dict())
    return dict(vars(row))


def _parse_nl_instruction(instruction: str) -> dict[str, Any]:
    """Deterministically parse completion qty, scrap items, and extra consumptions from NL text."""
    parsed: dict[str, Any] = {
        "work_order": None,
        "completed_qty": None,
        "scrap_hints": [],
        "extra_hints": [],
    }
    if not instruction:
        return parsed

    wo_m = _NL_WO_RE.search(instruction)
    if wo_m:
        parsed["work_order"] = wo_m.group(1)

    comp_m = _NL_COMPLETED_RE.search(instruction)
    if comp_m:
        parsed["completed_qty"] = float(comp_m.group(1))

    for sm in _NL_SCRAP_RE.finditer(instruction):
        parsed["scrap_hints"].append(
            {"qty": float(sm.group(1)), "hint": sm.group(2).strip().lower()}
        )

    for em in _NL_EXTRA_RE.finditer(instruction):
        parsed["extra_hints"].append(
            {"extra_qty": float(em.group(1)), "hint": em.group(2).strip().lower()}
        )

    return parsed


def _match_hint_to_item(hint: str, bom_rows: list[dict[str, Any]]) -> str | None:
    cleaned = (hint or "").strip().lower()
    if not cleaned:
        return None
    tokens = [t.rstrip("s") for t in cleaned.split() if len(t) > 1]
    for row in bom_rows:
        code = str(row.get("item_code") or "").lower()
        name = str(row.get("item_name") or "").lower()
        if cleaned == code or cleaned in code or cleaned in name:
            return str(row.get("item_code"))
        if tokens and any(tok in code or tok in name for tok in tokens):
            return str(row.get("item_code"))
    return None


def _get_bin_availability(fr: Any, item_code: str, warehouse: str | None, user: str) -> tuple[float, float]:
    if not warehouse or not schema_bouncer.has_permission("Bin", ptype="read", user=user):
        return 0.0, 0.0
    try:
        bins = fr.get_list(
            "Bin",
            filters={"item_code": item_code, "warehouse": warehouse},
            fields=["actual_qty", "reserved_qty"],
            limit_page_length=1,
        ) or []
        if not bins:
            return 0.0, 0.0
        actual = float(bins[0].get("actual_qty") or 0.0)
        reserved = float(bins[0].get("reserved_qty") or 0.0)
        return actual, reserved
    except Exception:
        return 0.0, 0.0


def _resolve_work_order_by_item(fr: Any, item_code: str) -> str | None:
    """Resolve the latest active Work Order for a production_item."""
    candidates = fr.get_list(
        "Work Order",
        filters={
            "production_item": item_code,
            "docstatus": 1,
            "status": ["in", ["In Process", "Not Started"]],
        },
        fields=["name", "status"],
        order_by="modified desc",
        limit_page_length=5,
    ) or []
    if not candidates:
        return None
    # Prefer In Process over Not Started if multiple returned
    for row in candidates:
        if row.get("status") == "In Process" and row.get("name"):
            return str(row["name"])
    return str(candidates[0]["name"]) if candidates[0].get("name") else None


def prepare_completion(args: dict[str, Any], user: str | None = None) -> dict[str, Any]:
    """Prepare a Manufacturing Manufacture Stock Entry & Backflush Check Card."""
    resolved_user = schema_bouncer.resolve_user(user)
    fr = _get_frappe()

    schema_bouncer.ensure_permission("Work Order", ptype="read", user=resolved_user)
    schema_bouncer.ensure_permission("Stock Entry", ptype="create", user=resolved_user)

    instruction = str(args.get("instruction") or "")
    nl = _parse_nl_instruction(instruction)

    wo_name = str(args.get("work_order") or nl.get("work_order") or "").strip()
    if not wo_name:
        item_hint = str(args.get("item_code") or args.get("production_item") or "").strip()
        if item_hint:
            wo_name = _resolve_work_order_by_item(fr, item_hint) or ""
    if not wo_name:
        raise ValueError("'work_order' or active 'item_code' is required (or specify Work Order ID in 'instruction')")

    wo_doc = fr.get_doc("Work Order", wo_name)
    schema_bouncer.ensure_permission("Work Order", ptype="read", user=resolved_user, doc=wo_doc)

    wo_status = str(getattr(wo_doc, "status", "In Process") or "In Process")
    planned_qty = float(getattr(wo_doc, "qty", 0.0) or 0.0)
    already_produced = float(getattr(wo_doc, "produced_qty", 0.0) or 0.0)
    pending_before = max(0.0, planned_qty - already_produced)

    completed_qty = args.get("completed_qty")
    if completed_qty is None:
        completed_qty = args.get("fg_completed_qty")
    if completed_qty is None:
        completed_qty = nl.get("completed_qty")
    if completed_qty is None:
        completed_qty = pending_before if pending_before > 0 else planned_qty
    completed_qty = float(completed_qty)
    if completed_qty <= 0:
        raise ValueError("completed_qty must be greater than 0")

    bom_no = getattr(wo_doc, "bom_no", None)
    fg_item = getattr(wo_doc, "production_item", None)
    fg_warehouse = getattr(wo_doc, "fg_warehouse", None)
    wip_warehouse = getattr(wo_doc, "wip_warehouse", None) or getattr(wo_doc, "source_warehouse", None)
    source_warehouse = getattr(wo_doc, "source_warehouse", None) or wip_warehouse
    scrap_warehouse = getattr(wo_doc, "scrap_warehouse", None) or source_warehouse or wip_warehouse
    company = getattr(wo_doc, "company", None)

    bom_rows: list[dict[str, Any]] = []
    bom_qty = 1.0
    if bom_no and schema_bouncer.has_permission("BOM", ptype="read", user=resolved_user):
        try:
            bom_doc = fr.get_doc("BOM", bom_no)
            bom_qty = float(getattr(bom_doc, "quantity", 1.0) or 1.0)
            bom_rows = [_row_to_dict(r) for r in (getattr(bom_doc, "items", []) or [])]
        except Exception:
            bom_rows = []

    if not bom_rows:
        # Fallback to Work Order required_items
        wo_req = getattr(wo_doc, "required_items", []) or []
        bom_qty = planned_qty or 1.0
        for r in wo_req:
            rd = _row_to_dict(r)
            bom_rows.append(
                {
                    "item_code": rd.get("item_code"),
                    "item_name": rd.get("item_name"),
                    "qty": float(rd.get("required_qty") or 0.0),
                    "stock_uom": rd.get("stock_uom"),
                    "source_warehouse": rd.get("source_warehouse") or wip_warehouse,
                    "rate": float(rd.get("rate") or 0.0),
                }
            )

    scale = completed_qty / (bom_qty or 1.0)

    # Merge explicit + NL extra consumptions
    extra_by_item: dict[str, float] = {}
    for item_override in (args.get("extra_consumptions") or []):
        if isinstance(item_override, dict) and item_override.get("item_code"):
            ic = str(item_override["item_code"])
            extra_by_item[ic] = extra_by_item.get(ic, 0.0) + float(item_override.get("extra_qty") or 0.0)

    for hint_entry in nl["extra_hints"]:
        matched_ic = _match_hint_to_item(hint_entry["hint"], bom_rows)
        if matched_ic:
            extra_by_item[matched_ic] = extra_by_item.get(matched_ic, 0.0) + float(hint_entry["extra_qty"])

    # Merge explicit + NL scrap items
    scrap_entries: list[dict[str, Any]] = []
    for s_override in (args.get("scrap_items") or []):
        if isinstance(s_override, dict) and s_override.get("item_code"):
            scrap_entries.append(
                {
                    "item_code": str(s_override["item_code"]),
                    "qty": float(s_override.get("qty") or 0.0),
                    "t_warehouse": s_override.get("t_warehouse") or scrap_warehouse,
                }
            )
    for hint_scrap in nl["scrap_hints"]:
        matched_ic = _match_hint_to_item(hint_scrap["hint"], bom_rows)
        if matched_ic:
            scrap_entries.append(
                {
                    "item_code": matched_ic,
                    "qty": float(hint_scrap["qty"]),
                    "t_warehouse": scrap_warehouse,
                }
            )

    stock_entry_items: list[dict[str, Any]] = []
    table_rows: list[dict[str, Any]] = []
    variance_diffs: list[dict[str, Any]] = []
    shortages: list[str] = []

    for row in bom_rows:
        item_code = str(row.get("item_code") or "")
        if not item_code:
            continue
        std_qty = round(float(row.get("qty") or 0.0) * scale, 4)
        extra_qty = round(extra_by_item.get(item_code, 0.0), 4)
        actual_consume_qty = round(std_qty + extra_qty, 4)
        wh = str(row.get("source_warehouse") or wip_warehouse or source_warehouse or "")

        actual_bin, reserved_bin = _get_bin_availability(fr, item_code, wh, resolved_user)
        shortage_qty = round(max(0.0, actual_consume_qty - actual_bin), 4)
        if shortage_qty > 0:
            shortages.append(f"{item_code} in {wh or 'Warehouse'}: need {actual_consume_qty}, available {actual_bin}")

        se_line: dict[str, Any] = {
            "item_code": item_code,
            "s_warehouse": wh,
            "qty": actual_consume_qty,
            "basic_rate": float(row.get("rate") or 0.0),
            "is_finished_item": 0,
            "is_scrap_item": 0,
        }
        if row.get("stock_uom") or row.get("uom"):
            se_line["uom"] = row.get("stock_uom") or row.get("uom")
        stock_entry_items.append(se_line)

        table_rows.append(
            {
                "item_code": item_code,
                "s_warehouse": wh,
                "qty": actual_consume_qty,
                "basic_rate": float(row.get("rate") or 0.0),
                "is_scrap_item": 0,
            }
        )
        if extra_qty > 0 or shortage_qty > 0:
            variance_diffs.append(
                {
                    "field": f"{item_code} ({wh or 'Warehouse'})",
                    "before": f"BOM {std_qty:g} | Bin {actual_bin:g} (Res {reserved_bin:g})",
                    "after": f"Consume {actual_consume_qty:g}" + (f" (Shortage {shortage_qty:g})" if shortage_qty > 0 else ""),
                    "severity": "warning" if shortage_qty > 0 else "info",
                }
            )

    # Finished Good line
    if fg_item:
        stock_entry_items.append(
            {
                "item_code": fg_item,
                "t_warehouse": fg_warehouse,
                "qty": completed_qty,
                "is_finished_item": 1,
                "is_scrap_item": 0,
            }
        )

    total_scrap_qty = 0.0
    for sc in scrap_entries:
        sc_qty = float(sc.get("qty") or 0.0)
        if sc_qty <= 0:
            continue
        total_scrap_qty += sc_qty
        stock_entry_items.append(
            {
                "item_code": sc["item_code"],
                "t_warehouse": sc.get("t_warehouse") or scrap_warehouse,
                "qty": sc_qty,
                "is_finished_item": 0,
                "is_scrap_item": 1,
                "secondary_item_type": "Scrap",
            }
        )
        table_rows.append(
            {
                "item_code": sc["item_code"],
                "t_warehouse": sc.get("t_warehouse") or scrap_warehouse,
                "qty": sc_qty,
                "is_scrap_item": 1,
                "secondary_item_type": "Scrap",
            }
        )
        variance_diffs.append(
            {
                "field": f"{sc['item_code']} Scrap",
                "before": 0.0,
                "after": sc_qty,
                "severity": "warning",
            }
        )

    pending_after = round(max(0.0, planned_qty - (already_produced + completed_qty)), 4)
    yield_pct = round((completed_qty / (completed_qty + total_scrap_qty)) * 100, 1) if completed_qty > 0 else 0.0

    want_submit = bool(args.get("submit"))
    can_submit = schema_bouncer.has_permission("Stock Entry", ptype="submit", user=resolved_user)
    operation = "create_submitted" if (want_submit and can_submit) else "create_draft"

    se_payload: dict[str, Any] = {
        "stock_entry_type": "Manufacture",
        "purpose": "Manufacture",
        "work_order": wo_name,
        "from_bom": 1,
        "bom_no": bom_no,
        "fg_completed_qty": completed_qty,
        "from_warehouse": wip_warehouse,
        "to_warehouse": fg_warehouse,
        "items": stock_entry_items,
    }
    if company:
        se_payload["company"] = company

    minted = write_gate.mint_token(
        user=resolved_user,
        doctype="Stock Entry",
        operation=operation,
        doc_payload=se_payload,
    )

    if wo_status not in ("In Process", "Not Started"):
        banner_severity = "warning"
        banner_title = f"Work Order {wo_name} is '{wo_status}'"
        banner_msg = "Verify Work Order status before committing Manufacture Stock Entry."
    elif shortages:
        banner_severity = "warning"
        banner_title = f"Stock Shortage Detected ({len(shortages)} item(s))"
        banner_msg = "; ".join(shortages)
    else:
        banner_severity = "success"
        banner_title = f"Backflush Ready for {wo_name}"
        banner_msg = f"All raw materials available for {completed_qty:g} unit(s) of {fg_item or 'Finished Good'}."

    components: list[dict[str, Any]] = [
        {
            "id": "root",
            "component": "Column",
            "children": ["kpi_row", "banner", "backflush_table", "variance_diff", "action_bar"],
        },
        {
            "id": "kpi_row",
            "component": "Row",
            "children": ["kpi_planned", "kpi_completed", "kpi_yield", "kpi_pending"],
        },
        {
            "id": "kpi_planned",
            "component": "ErpKpiCard",
            "label": "Planned Qty",
            "value": {"@path": "/kpis/plannedQty"},
        },
        {
            "id": "kpi_completed",
            "component": "ErpKpiCard",
            "label": "Completed Qty",
            "value": {"@path": "/kpis/completedQty"},
        },
        {
            "id": "kpi_yield",
            "component": "ErpKpiCard",
            "label": "Yield %",
            "value": {"@path": "/kpis/yieldPct"},
            "unit": "%",
        },
        {
            "id": "kpi_pending",
            "component": "ErpKpiCard",
            "label": "Pending Qty",
            "value": {"@path": "/kpis/pendingQty"},
        },
        {
            "id": "banner",
            "component": "ErpStatusBanner",
            "severity": banner_severity,
            "title": banner_title,
            "message": banner_msg,
            "details": shortages,
        },
        {
            "id": "backflush_table",
            "component": "ErpChildTable",
            "parentDoctype": "Stock Entry",
            "childDoctype": "Stock Entry Detail",
            "fieldname": "items",
            "readOnly": False,
            "columns": [
                {"fieldname": "item_code", "label": "Item"},
                {"fieldname": "s_warehouse", "label": "Source Warehouse"},
                {"fieldname": "t_warehouse", "label": "Target Warehouse"},
                {"fieldname": "qty", "label": "Consume / Scrap Qty"},
                {"fieldname": "secondary_item_type", "label": "Secondary Type"},
                {"fieldname": "is_scrap_item", "label": "Scrap"},
            ],
            "rows": {"@path": "/items"},
        },
        {
            "id": "variance_diff",
            "component": "ErpDiffView",
            "title": "BOM Variance & Bin Stock Check",
            "diffs": {"@path": "/variances"},
        },
        {
            "id": "action_bar",
            "component": "ErpActionBar",
            "doctype": "Stock Entry",
            "writeGateToken": minted["token"],
            "summaryText": f"Create Manufacture Stock Entry ({operation}) for {wo_name} ({completed_qty:g} units)",
            "actions": [
                {
                    "label": "Create Manufacture Stock Entry",
                    "variant": "primary",
                    "actionName": "a2f_commit_action",
                    "requiresConfirm": True,
                    "requiredPermission": "create",
                }
            ],
        },
    ]

    data_model = {
        "kpis": {
            "plannedQty": planned_qty,
            "completedQty": completed_qty,
            "yieldPct": yield_pct,
            "pendingQty": pending_after,
        },
        "items": table_rows,
        "variances": variance_diffs,
    }

    surface_id = f"mfg-backflush-{wo_name}"
    envelope = a2ui_validator.build_surface_envelope(surface_id, components, data_model)
    bounced = a2ui_validator.validate_and_bounce_surface(envelope, user=resolved_user)

    return tool_response(
        f"Prepared Manufacture Stock Entry for {wo_name}: completed={completed_qty:g}, shortages={len(shortages)}.",
        surface=bounced,
        extra={
            "writeGateToken": minted["token"],
            "expiresAt": minted["expires_at"],
            "workOrder": wo_name,
            "shortages": shortages,
            "operation": operation,
        },
    )
