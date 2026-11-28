"""Workflow 1: AI Document Inbox -> Reconciliation Card -> Write-Gated Draft Purchase Invoice."""

from __future__ import annotations

import difflib
import re
import sys
from typing import Any

from a2frappe.a2frappe.bouncer import a2ui_validator, schema_bouncer, write_gate
from a2frappe.a2frappe.workflows.core_tools import tool_response

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - standalone unit test fallback
    frappe = None  # type: ignore[assignment]


def _get_frappe() -> Any:
    if frappe is not None:
        return frappe
    mod = sys.modules.get("frappe")
    if mod is None:
        raise RuntimeError("Frappe framework is not initialized")
    return mod


def _similarity(a: str, b: str) -> float:
    a_clean = (a or "").strip().lower()
    b_clean = (b or "").strip().lower()
    if not a_clean or not b_clean:
        return 0.0
    if a_clean == b_clean:
        return 1.0
    ratio = difflib.SequenceMatcher(None, a_clean, b_clean).ratio()
    if a_clean in b_clean or b_clean in a_clean:
        ratio = max(ratio, 0.85)
    return round(ratio, 3)


def _parse_raw_invoice_text(raw_text: str) -> dict[str, Any]:
    """Extract basic structured invoice fields when raw text is provided."""
    parsed: dict[str, Any] = {"items": []}
    if not raw_text:
        return parsed

    sup_m = re.search(r"(?:Supplier|Vendor|From)\s*:\s*(.+)", raw_text, re.IGNORECASE)
    if sup_m:
        parsed["supplier_name"] = sup_m.group(1).strip()

    bill_m = re.search(r"(?:Invoice\s*(?:No|#|Number)?|Bill\s*No)\s*[:#]?\s*([A-Za-z0-9\-_/]+)", raw_text, re.IGNORECASE)
    if bill_m:
        parsed["bill_no"] = bill_m.group(1).strip()

    date_m = re.search(r"(?:Date|Bill\s*Date)\s*:\s*(\d{4}-\d{2}-\d{2})", raw_text, re.IGNORECASE)
    if date_m:
        parsed["bill_date"] = date_m.group(1).strip()

    line_re = re.compile(r"[-*]\s*(.+?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*@\s*(\d+(?:\.\d+)?)")
    for m in line_re.finditer(raw_text):
        parsed["items"].append(
            {
                "description": m.group(1).strip(),
                "qty": float(m.group(2)),
                "rate": float(m.group(3)),
            }
        )
    return parsed


def _match_supplier(fr: Any, supplier_hint: str, user: str) -> tuple[str | None, float, list[dict[str, Any]]]:
    if not schema_bouncer.has_permission("Supplier", ptype="read", user=user):
        return None, 0.0, []
    rows = fr.get_list("Supplier", fields=["name", "supplier_name"], limit_page_length=100) or []
    scored: list[tuple[float, dict[str, Any]]] = []
    for row in rows:
        name = str(row.get("name") or "")
        label = str(row.get("supplier_name") or name)
        score = max(_similarity(supplier_hint, name), _similarity(supplier_hint, label))
        scored.append((score, {"value": name, "label": label, "score": score}))

    scored.sort(key=lambda item: item[0], reverse=True)
    candidates = [item[1] for item in scored[:5]]
    if not scored:
        return (supplier_hint or None), 0.0, []
    best_score, best_cand = scored[0]
    if best_score < 0.35 and supplier_hint:
        return None, best_score, candidates
    return best_cand["value"], best_score, candidates


def _match_item(
    line: dict[str, Any],
    catalog_items: list[dict[str, Any]],
) -> tuple[str | None, float, str | None, list[dict[str, Any]]]:
    code_hint = str(line.get("item_code") or "").strip()
    desc_hint = str(line.get("item_name") or line.get("description") or code_hint).strip()

    scored: list[tuple[float, dict[str, Any], str | None]] = []
    for item in catalog_items:
        icode = str(item.get("name") or item.get("item_code") or "")
        iname = str(item.get("item_name") or icode)
        uom = item.get("stock_uom")
        if code_hint and code_hint.lower() == icode.lower():
            score = 1.0
        else:
            score = max(
                _similarity(code_hint, icode) if code_hint else 0.0,
                _similarity(desc_hint, icode),
                _similarity(desc_hint, iname),
            )
        scored.append((score, {"value": icode, "label": f"{icode} — {iname}", "score": score}, uom))

    scored.sort(key=lambda entry: entry[0], reverse=True)
    candidates = [entry[1] for entry in scored[:5]]
    if not scored:
        return (code_hint or None), 0.0, line.get("uom"), []
    best_score, best_cand, best_uom = scored[0]
    if best_score < 0.35:
        return None, best_score, line.get("uom"), candidates
    return best_cand["value"], best_score, line.get("uom") or best_uom, candidates


def _fetch_open_po_lines(
    fr: Any,
    supplier: str | None,
    po_hint: str | None,
    user: str,
) -> tuple[str | None, list[dict[str, Any]]]:
    if not supplier or not schema_bouncer.has_permission("Purchase Order", ptype="read", user=user):
        return None, []

    filters: dict[str, Any] = {
        "supplier": supplier,
        "docstatus": 1,
        "status": ["not in", ["Completed", "Closed", "Cancelled"]],
    }
    if po_hint:
        filters["name"] = po_hint

    pos = fr.get_list(
        "Purchase Order",
        filters=filters,
        fields=["name", "grand_total", "currency"],
        limit_page_length=5,
    ) or []
    if not pos:
        return None, []

    po_name = str(pos[0]["name"])
    try:
        po_doc = fr.get_doc("Purchase Order", po_name)
        po_items = getattr(po_doc, "items", []) or []
        lines = []
        for row in po_items:
            row_dict = row.as_dict() if hasattr(row, "as_dict") else (row if isinstance(row, dict) else vars(row))
            lines.append(row_dict)
        return po_name, lines
    except Exception:
        return po_name, []


def _check_duplicate_bill(
    fr: Any,
    supplier: str | None,
    bill_no: str | None,
    user: str,
) -> list[str]:
    if not supplier or not bill_no:
        return []
    if not schema_bouncer.has_permission("Purchase Invoice", ptype="read", user=user):
        return []
    existing = fr.get_list(
        "Purchase Invoice",
        filters={"supplier": supplier, "bill_no": bill_no, "docstatus": ["!=", 2]},
        fields=["name"],
        limit_page_length=5,
    ) or []
    return [str(r["name"]) for r in existing if r.get("name")]


def _resolve_company(fr: Any, requested_company: str | None) -> str | None:
    if requested_company:
        return requested_company
    try:
        defaults = getattr(fr, "defaults", None)
        if defaults and hasattr(defaults, "get_user_default"):
            comp = defaults.get_user_default("Company")
            if comp:
                return comp
    except Exception:
        pass
    try:
        companies = fr.get_list("Company", fields=["name"], limit_page_length=1) or []
        if companies:
            return str(companies[0]["name"])
    except Exception:
        pass
    return None


def analyze_invoice(args: dict[str, Any], user: str | None = None) -> dict[str, Any]:
    """Analyze an extracted/uploaded vendor invoice and emit a write-gated Reconciliation Card."""
    resolved_user = schema_bouncer.resolve_user(user)
    fr = _get_frappe()

    schema_bouncer.ensure_permission("Purchase Invoice", ptype="create", user=resolved_user)

    raw_parsed = _parse_raw_invoice_text(str(args.get("raw_text") or ""))
    supplier_hint = str(args.get("supplier") or args.get("supplier_name") or raw_parsed.get("supplier_name") or "").strip()
    bill_no = str(args.get("bill_no") or args.get("invoice_number") or raw_parsed.get("bill_no") or "").strip()
    bill_date = str(args.get("bill_date") or args.get("invoice_date") or raw_parsed.get("bill_date") or "").strip()
    due_date = str(args.get("due_date") or "").strip()
    currency = str(args.get("currency") or "USD").strip()
    company = _resolve_company(fr, args.get("company"))
    raw_items = args.get("items") if isinstance(args.get("items"), list) else raw_parsed.get("items", [])

    matched_supplier, supplier_conf, supplier_candidates = _match_supplier(fr, supplier_hint, resolved_user)
    duplicates = _check_duplicate_bill(fr, matched_supplier, bill_no, resolved_user)

    catalog_items: list[dict[str, Any]] = []
    if schema_bouncer.has_permission("Item", ptype="read", user=resolved_user):
        catalog_items = fr.get_list("Item", fields=["name", "item_name", "stock_uom"], limit_page_length=200) or []

    matched_po, po_lines = _fetch_open_po_lines(fr, matched_supplier, args.get("purchase_order"), resolved_user)
    po_by_item = {str(line.get("item_code")): line for line in po_lines if line.get("item_code")}

    invoice_items_payload: list[dict[str, Any]] = []
    match_rows_data: list[dict[str, Any]] = [
        {
            "key": "supplier",
            "sourceLabel": "Vendor / Supplier",
            "sourceValue": supplier_hint or "(unspecified)",
            "matchedValue": matched_supplier,
            "confidence": supplier_conf,
            "candidates": supplier_candidates,
        }
    ]
    diffs_data: list[dict[str, Any]] = []
    invoice_total = 0.0
    po_matched_total = 0.0
    conf_scores = [supplier_conf]

    for idx, raw_line in enumerate(raw_items):
        if not isinstance(raw_line, dict):
            continue
        qty = float(raw_line.get("qty") or 0)
        rate = float(raw_line.get("rate") or 0)
        line_amount = round(qty * rate, 2)
        invoice_total += line_amount

        matched_code, item_conf, resolved_uom, item_candidates = _match_item(raw_line, catalog_items)
        conf_scores.append(item_conf)

        po_line = po_by_item.get(matched_code or "")
        po_qty = float(po_line.get("qty") or 0) if po_line else None
        po_rate = float(po_line.get("rate") or 0) if po_line else None
        if po_line and po_qty is not None and po_rate is not None:
            po_matched_total += round(po_qty * po_rate, 2)
            if abs(rate - po_rate) > 0.001:
                diffs_data.append(
                    {
                        "field": f"{matched_code} Rate",
                        "before": po_rate,
                        "after": rate,
                        "severity": "warning" if rate > po_rate else "info",
                    }
                )
            if abs(qty - po_qty) > 0.001:
                diffs_data.append(
                    {
                        "field": f"{matched_code} Qty",
                        "before": po_qty,
                        "after": qty,
                        "severity": "warning" if qty > po_qty else "info",
                    }
                )
        else:
            diffs_data.append(
                {
                    "field": f"{matched_code or raw_line.get('description') or f'Line {idx + 1}'} PO Match",
                    "before": "No open PO line",
                    "after": f"{qty} @ {rate}",
                    "severity": "warning",
                }
            )

        payload_line: dict[str, Any] = {
            "item_code": matched_code or raw_line.get("item_code") or "",
            "qty": qty,
            "rate": rate,
        }
        if resolved_uom:
            payload_line["uom"] = resolved_uom
        if matched_po:
            payload_line["purchase_order"] = matched_po
        if po_line and po_line.get("name"):
            payload_line["po_detail"] = po_line["name"]
        invoice_items_payload.append(payload_line)

        match_rows_data.append(
            {
                "key": f"item_{idx}",
                "sourceLabel": f"Line {idx + 1}: {raw_line.get('description') or raw_line.get('item_code') or 'Item'}",
                "sourceValue": f"{qty} × {rate} ({currency})",
                "matchedValue": matched_code,
                "confidence": item_conf,
                "candidates": item_candidates,
            }
        )

    invoice_total = round(invoice_total, 2)
    po_matched_total = round(po_matched_total, 2)
    variance = round(invoice_total - po_matched_total, 2)
    avg_confidence = round((sum(conf_scores) / len(conf_scores)) * 100, 1) if conf_scores else 0.0

    doc_payload: dict[str, Any] = {
        "supplier": matched_supplier or supplier_hint,
        "bill_no": bill_no,
        "currency": currency,
        "items": invoice_items_payload,
    }
    if bill_date:
        doc_payload["bill_date"] = bill_date
    if due_date:
        doc_payload["due_date"] = due_date
    if company:
        doc_payload["company"] = company

    minted = write_gate.mint_token(
        user=resolved_user,
        doctype="Purchase Invoice",
        operation="create_draft",
        doc_payload=doc_payload,
    )

    if duplicates:
        banner_severity = "danger"
        banner_title = f"Duplicate Bill Number Detected ({bill_no})"
        banner_msg = f"Existing Purchase Invoice(s): {', '.join(duplicates)} for {matched_supplier}."
    elif variance > 0.01:
        banner_severity = "warning"
        banner_title = f"PO Variance Detected (+{variance:.2f} {currency})"
        banner_msg = f"Matched PO {matched_po or 'None'}; review rate/qty diffs before creating Draft Purchase Invoice."
    else:
        banner_severity = "success"
        banner_title = "Invoice Ready for Draft Purchase Invoice"
        banner_msg = f"Matched supplier {matched_supplier or supplier_hint} and {len(invoice_items_payload)} line(s)."

    match_ids = [f"match_{idx}" for idx in range(len(match_rows_data))]
    components: list[dict[str, Any]] = [
        {
            "id": "root",
            "component": "Column",
            "children": ["banner", "kpi_row", "matches_col", "diff_view", "print_preview", "action_bar"],
        },
        {
            "id": "banner",
            "component": "ErpStatusBanner",
            "severity": banner_severity,
            "title": banner_title,
            "message": banner_msg,
            "details": duplicates if duplicates else [],
        },
        {
            "id": "kpi_row",
            "component": "Row",
            "children": ["kpi_inv_total", "kpi_po_total", "kpi_variance", "kpi_conf"],
        },
        {
            "id": "kpi_inv_total",
            "component": "ErpKpiCard",
            "label": "Invoice Total",
            "value": {"@path": "/kpis/invoiceTotal"},
            "currency": currency,
        },
        {
            "id": "kpi_po_total",
            "component": "ErpKpiCard",
            "label": "Matched PO Total",
            "value": {"@path": "/kpis/poTotal"},
            "currency": currency,
        },
        {
            "id": "kpi_variance",
            "component": "ErpKpiCard",
            "label": "Variance",
            "value": {"@path": "/kpis/variance"},
            "currency": currency,
            "trend": "up" if variance > 0 else ("down" if variance < 0 else "flat"),
        },
        {
            "id": "kpi_conf",
            "component": "ErpKpiCard",
            "label": "Avg Confidence %",
            "value": {"@path": "/kpis/confidence"},
            "unit": "%",
        },
        {
            "id": "matches_col",
            "component": "Column",
            "children": match_ids,
        },
        {
            "id": "diff_view",
            "component": "ErpDiffView",
            "title": "PO vs. Invoice Comparison",
            "diffs": {"@path": "/diffs"},
        },
        {
            "id": "print_preview",
            "component": "ErpPrintPreview",
            "doctype": "Purchase Invoice",
            "docname": "NEW-DRAFT",
            "header": {"@path": "/preview/header"},
            "lines": {"@path": "/preview/lines"},
            "totals": {"@path": "/preview/totals"},
        },
        {
            "id": "action_bar",
            "component": "ErpActionBar",
            "doctype": "Purchase Invoice",
            "writeGateToken": minted["token"],
            "summaryText": f"Create Draft Purchase Invoice for {matched_supplier or supplier_hint} ({invoice_total:.2f} {currency})",
            "actions": [
                {
                    "label": "Create Draft Purchase Invoice",
                    "variant": "primary",
                    "actionName": "a2f_commit_action",
                    "requiresConfirm": True,
                    "requiredPermission": "create",
                }
            ],
        },
    ]

    for idx, mr in enumerate(match_rows_data):
        components.append(
            {
                "id": f"match_{idx}",
                "component": "ErpMatchRow",
                "sourceLabel": mr["sourceLabel"],
                "sourceValue": mr["sourceValue"],
                "matchedDoctype": "Supplier" if idx == 0 else "Item",
                "matchedValue": {"@path": f"/matches/{idx}/matchedValue"},
                "confidence": mr["confidence"],
                "candidates": mr["candidates"],
            }
        )

    data_model = {
        "kpis": {
            "invoiceTotal": invoice_total,
            "poTotal": po_matched_total,
            "variance": variance,
            "confidence": avg_confidence,
        },
        "matches": match_rows_data,
        "diffs": diffs_data,
        "preview": {
            "header": {
                "supplier": matched_supplier or supplier_hint,
                "bill_no": bill_no,
                "bill_date": bill_date,
                "currency": currency,
                "purchase_order": matched_po,
            },
            "lines": invoice_items_payload,
            "totals": {"grand_total": invoice_total, "currency": currency},
        },
    }

    surface_id = f"inbox-reconcile-{bill_no or 'draft'}"
    envelope = a2ui_validator.build_surface_envelope(surface_id, components, data_model)
    bounced = a2ui_validator.validate_and_bounce_surface(envelope, user=resolved_user)

    return tool_response(
        f"Analyzed invoice {bill_no or '(no bill_no)'} for {matched_supplier or supplier_hint}: total {invoice_total:.2f} {currency}, duplicate_bills={len(duplicates)}.",
        surface=bounced,
        extra={
            "writeGateToken": minted["token"],
            "expiresAt": minted["expires_at"],
            "duplicateBills": duplicates,
            "matchedSupplier": matched_supplier,
            "matchedPurchaseOrder": matched_po,
        },
    )
