"""Core MCP workflow tools: workspace, doctype query, surface composer, and app-only tools."""

from __future__ import annotations

import copy
import sys
from typing import Any

from a2frappe.a2frappe.bouncer import a2ui_validator, schema_bouncer, write_gate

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


def tool_response(
    summary_text: str,
    surface: list[dict[str, Any]] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build an MCP Apps-compliant tool result payload."""
    structured: dict[str, Any] = {}
    if surface is not None:
        surface_id = None
        for msg in surface:
            if "createSurface" in msg:
                surface_id = msg["createSurface"].get("surfaceId")
                break
        structured["surface"] = surface
        structured["messages"] = surface
        if surface_id:
            structured["surfaceId"] = surface_id
    if extra:
        structured.update(extra)
    return {
        "content": [{"type": "text", "text": summary_text}],
        "structuredContent": structured,
    }


def _safe_count(fr: Any, doctype: str, filters: dict[str, Any], user: str) -> int | None:
    if not schema_bouncer.has_permission(doctype, ptype="read", user=user):
        return None
    try:
        rows = fr.get_list(doctype, filters=filters, fields=["name"], limit_page_length=100) or []
        return len(rows)
    except Exception:
        return None


def open_workspace(args: dict[str, Any] | None, user: str | None = None) -> dict[str, Any]:
    """Open the default ERPNext workspace surface (all arguments optional)."""
    args = args or {}
    resolved_user = schema_bouncer.resolve_user(user)
    fr = _get_frappe()

    kpi_specs = [
        ("Purchase Invoice", {"docstatus": 0}, "Draft Purchase Invoices"),
        ("Purchase Order", {"docstatus": 1, "per_billed": ["<", 100]}, "Open Purchase Orders"),
        ("Work Order", {"docstatus": 1, "status": "In Process"}, "Active Work Orders"),
        ("Stock Entry", {"docstatus": 0}, "Draft Stock Entries"),
    ]

    kpi_ids: list[str] = []
    components: list[dict[str, Any]] = [
        {
            "id": "root",
            "component": "Column",
            "children": ["header_banner", "kpi_row", "quick_info"],
        },
        {
            "id": "header_banner",
            "component": "ErpStatusBanner",
            "severity": "info",
            "title": "ERPNext Workspace",
            "message": f"Signed in as {resolved_user}. Use AI Document Inbox or Manufacturing Backflush workflows, or query any permitted DocType.",
        },
        {
            "id": "kpi_row",
            "component": "Row",
            "children": kpi_ids,
        },
        {
            "id": "quick_info",
            "component": "Text",
            "text": {"@path": "/summaryText"},
        },
    ]

    data_model: dict[str, Any] = {
        "kpis": {},
        "summaryText": "Ready for Document Inbox reconciliation, Manufacturing BOM backflush, and permission-checked ERP queries.",
    }

    for idx, (dt, flt, label) in enumerate(kpi_specs):
        count = _safe_count(fr, dt, flt, resolved_user)
        if count is None:
            continue
        kid = f"kpi_{idx}"
        key = dt.lower().replace(" ", "_")
        kpi_ids.append(kid)
        data_model["kpis"][key] = count
        components.append(
            {
                "id": kid,
                "component": "ErpKpiCard",
                "label": label,
                "value": {"@path": f"/kpis/{key}"},
                "trend": "flat",
            }
        )

    focus_dt = args.get("doctype")
    if isinstance(focus_dt, str) and focus_dt.strip():
        return query_doctype(
            {
                "doctype": focus_dt.strip(),
                "filters": args.get("filters") or {},
                "limit": args.get("limit", 15),
            },
            user=resolved_user,
        )

    envelope = a2ui_validator.build_surface_envelope("workspace-home", components, data_model)
    bounced = a2ui_validator.validate_and_bounce_surface(envelope, user=resolved_user)
    return tool_response(
        f"Opened ERPNext workspace for {resolved_user} ({len(kpi_ids)} permitted KPIs).",
        surface=bounced,
    )


def query_doctype(args: dict[str, Any], user: str | None = None) -> dict[str, Any]:
    """Read-only DocType query emitting a permission-bounced ErpRecordList or detail surface."""
    resolved_user = schema_bouncer.resolve_user(user)
    fr = _get_frappe()

    doctype = args.get("doctype")
    if not isinstance(doctype, str) or not doctype.strip():
        raise ValueError("'doctype' is required")
    doctype = doctype.strip()

    schema = schema_bouncer.get_permitted_schema(doctype, user=resolved_user, ptype="read")
    if not schema["permitted"]:
        raise schema_bouncer._permission_error(
            f"User '{resolved_user}' does not have read permission on '{doctype}'"
        )

    docname = args.get("docname") or args.get("name")
    if isinstance(docname, str) and docname.strip():
        return fetch_record_detail({"doctype": doctype, "docname": docname.strip()}, user=resolved_user)

    permitted_fields = set(schema["permitted_fieldnames"]) | schema_bouncer.STANDARD_READABLE_FIELDS
    requested_fields = args.get("fields")
    if isinstance(requested_fields, list) and requested_fields:
        query_fields = [f for f in requested_fields if isinstance(f, str) and f in permitted_fields]
        if "name" not in query_fields:
            query_fields.insert(0, "name")
    else:
        schema_fields = [
            f["fieldname"] for f in schema.get("fields", []) if not f.get("hidden")
        ][:5]
        query_fields = ["name", *[f for f in schema_fields if f != "name"]]

    raw_filters = args.get("filters")
    safe_filters: dict[str, Any] = {}
    if isinstance(raw_filters, dict):
        for k, v in raw_filters.items():
            if k in permitted_fields:
                safe_filters[k] = v

    limit = max(1, min(int(args.get("limit") or 20), 100))
    list_kwargs: dict[str, Any] = {
        "fields": query_fields,
        "filters": safe_filters,
        "limit_page_length": limit,
    }
    if isinstance(args.get("order_by"), str) and args["order_by"].strip():
        list_kwargs["order_by"] = args["order_by"].strip()

    raw_rows = fr.get_list(doctype, **list_kwargs) or []
    filtered_rows = [
        schema_bouncer.filter_record_fields(doctype, dict(row), user=resolved_user, ptype="read")
        for row in raw_rows
    ]

    columns = [{"fieldname": fn, "label": fn.replace("_", " ").title()} for fn in query_fields]
    surface_id = f"query-{doctype.lower().replace(' ', '-')}"
    components = [
        {
            "id": "root",
            "component": "Column",
            "children": ["banner", "record_list"],
        },
        {
            "id": "banner",
            "component": "ErpStatusBanner",
            "severity": "info",
            "title": f"{doctype} ({len(filtered_rows)} records)",
            "message": f"Showing up to {limit} permitted records.",
        },
        {
            "id": "record_list",
            "component": "ErpRecordList",
            "doctype": doctype,
            "columns": columns,
            "rows": {"@path": "/records"},
            "onSelectAction": "a2f_fetch_record_detail",
            "emptyText": f"No {doctype} records matched.",
        },
    ]
    data_model = {"records": filtered_rows}
    envelope = a2ui_validator.build_surface_envelope(surface_id, components, data_model)
    bounced = a2ui_validator.validate_and_bounce_surface(envelope, user=resolved_user)

    return tool_response(
        f"Found {len(filtered_rows)} permitted {doctype} record(s).",
        surface=bounced,
        extra={"doctype": doctype, "count": len(filtered_rows)},
    )


def render_surface(args: dict[str, Any], user: str | None = None) -> dict[str, Any]:
    """Validate and bounce an LLM-composed A2UI v1.0 surface."""
    resolved_user = schema_bouncer.resolve_user(user)
    messages = args.get("messages")
    if messages is None:
        surface_id = args.get("surfaceId") or args.get("surface_id") or "custom-surface"
        components = args.get("components")
        if not isinstance(components, list):
            raise a2ui_validator.A2UIValidationError("Provide either 'messages' or 'components'")
        data_model = args.get("dataModel") if "dataModel" in args else args.get("data_model", {})
        catalog_id = args.get("catalogId") or args.get("catalog_id") or a2ui_validator.CATALOG_ERP_V1
        messages = a2ui_validator.build_surface_envelope(
            surface_id=surface_id,
            components=components,
            data_model=data_model if isinstance(data_model, dict) else {},
            catalog_id=catalog_id,
        )

    bounced = a2ui_validator.validate_and_bounce_surface(messages, user=resolved_user)
    return tool_response("Rendered validated A2UI v1.0 surface.", surface=bounced)


def commit_action(args: dict[str, Any], user: str | None = None) -> dict[str, Any]:
    """App-only tool redeeming a write-gate token and committing the Frappe mutation."""
    resolved_user = schema_bouncer.resolve_user(user)
    token = args.get("token")
    if not isinstance(token, str) or not token.strip():
        raise write_gate.WriteGateError("'token' is required")
    overrides = args.get("overrides")

    result = write_gate.consume_and_commit(
        token=token.strip(),
        user=resolved_user,
        overrides=overrides,
    )
    return tool_response(
        f"Committed {result['doctype']} {result['docname']} (docstatus={result['docstatus']}).",
        surface=result.get("surface"),
        extra={
            "ok": result["ok"],
            "doctype": result["doctype"],
            "docname": result["docname"],
            "docstatus": result["docstatus"],
        },
    )


def fetch_record_detail(args: dict[str, Any], user: str | None = None) -> dict[str, Any]:
    """App-only tool fetching a full permission-filtered Frappe record (supports child pagination)."""
    resolved_user = schema_bouncer.resolve_user(user)
    fr = _get_frappe()

    doctype = args.get("doctype")
    docname = args.get("docname") or args.get("name")
    if not isinstance(doctype, str) or not doctype.strip():
        raise ValueError("'doctype' is required")
    if not isinstance(docname, str) or not docname.strip():
        raise ValueError("'docname' is required")

    doctype = doctype.strip()
    docname = docname.strip()

    schema_bouncer.ensure_permission(doctype, ptype="read", user=resolved_user)
    doc = fr.get_doc(doctype, docname)
    schema_bouncer.ensure_permission(doctype, ptype="read", user=resolved_user, doc=doc)

    raw_dict = doc.as_dict() if hasattr(doc, "as_dict") else copy.deepcopy(vars(doc))
    filtered = schema_bouncer.filter_record_fields(doctype, raw_dict, user=resolved_user, ptype="read")

    child_field = args.get("child_field")
    offset = max(0, int(args.get("offset") or 0))
    limit = max(1, min(int(args.get("limit") or 50), 200))
    pagination: dict[str, Any] | None = None
    if isinstance(child_field, str) and isinstance(filtered.get(child_field), list):
        rows = filtered[child_field]
        total_rows = len(rows)
        filtered[child_field] = rows[offset : offset + limit]
        pagination = {
            "child_field": child_field,
            "offset": offset,
            "limit": limit,
            "total_rows": total_rows,
            "has_more": offset + limit < total_rows,
        }

    schema = schema_bouncer.get_permitted_schema(doctype, user=resolved_user, ptype="read")
    field_ids: list[str] = []
    components: list[dict[str, Any]] = [
        {"id": "root", "component": "Column", "children": ["preview", "fields_col"]},
        {
            "id": "preview",
            "component": "ErpPrintPreview",
            "doctype": doctype,
            "docname": docname,
            "header": {"@path": "/record"},
            "lines": {"@path": "/lines"},
            "totals": {"@path": "/totals"},
        },
        {"id": "fields_col", "component": "Column", "children": field_ids},
    ]

    for field_meta in schema.get("fields", [])[:10]:
        fn = field_meta["fieldname"]
        if fn not in filtered or field_meta.get("fieldtype") == "Table":
            continue
        fid = f"field_{fn}"
        field_ids.append(fid)
        components.append(
            {
                "id": fid,
                "component": "ErpField",
                "doctype": doctype,
                "fieldname": fn,
                "fieldtype": field_meta.get("fieldtype", "Data"),
                "label": field_meta.get("label", fn),
                "value": {"@path": f"/record/{fn}"},
                "readOnly": True,
            }
        )

    lines = filtered.get("items") if isinstance(filtered.get("items"), list) else []
    data_model = {
        "record": filtered,
        "lines": lines,
        "totals": {"docstatus": filtered.get("docstatus", 0)},
    }
    envelope = a2ui_validator.build_surface_envelope(
        f"detail-{doctype.lower().replace(' ', '-')}-{docname}",
        components,
        data_model,
    )
    bounced = a2ui_validator.validate_and_bounce_surface(envelope, user=resolved_user)

    extra: dict[str, Any] = {"doctype": doctype, "docname": docname, "record": filtered}
    if pagination:
        extra["pagination"] = pagination

    return tool_response(
        f"Loaded {doctype} {docname}.",
        surface=bounced,
        extra=extra,
    )


def resolve_link(args: dict[str, Any], user: str | None = None) -> dict[str, Any]:
    """App-only tool providing permission-checked Link autocomplete options."""
    resolved_user = schema_bouncer.resolve_user(user)
    doctype = args.get("doctype")
    if not isinstance(doctype, str) or not doctype.strip():
        raise ValueError("'doctype' is required")

    options = schema_bouncer.resolve_link_options(
        doctype=doctype.strip(),
        txt=str(args.get("txt") or ""),
        filters=args.get("filters"),
        limit=int(args.get("limit") or 20),
        user=resolved_user,
    )
    return tool_response(
        f"Resolved {len(options)} option(s) for {doctype.strip()}.",
        surface=None,
        extra={"doctype": doctype.strip(), "options": options},
    )
