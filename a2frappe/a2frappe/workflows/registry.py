"""Tool registry exposing core, workflow, and app-only MCP tools."""

from __future__ import annotations

from typing import Any

from a2frappe.a2frappe.workflows import core_tools, document_inbox, mfg_backflush

UI_SURFACE_URI = "ui://a2frappe/surface.html"


def get_tools() -> list[dict[str, Any]]:
    """Return the complete list of MCP tool definitions and handlers."""
    return [
        {
            "name": "a2f_open_workspace",
            "title": "Open ERPNext Workspace",
            "description": (
                "Open the interactive Frappe/ERPNext A2UI workspace showing permitted KPIs "
                "or optionally focusing on a specific DocType."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "doctype": {"type": "string", "description": "Optional DocType to open immediately"},
                    "filters": {"type": "object", "description": "Optional DocType filters"},
                    "limit": {"type": "integer", "description": "Optional max rows"},
                },
                "additionalProperties": False,
            },
            "meta": {
                "ui": {"resourceUri": UI_SURFACE_URI},
                "com.google.antigravity/ui": {
                    "entrypoints": [
                        {"type": "aux_pane", "title": "ERPNext Workspace"},
                        {"type": "global", "title": "ERPNext"},
                    ]
                },
            },
            "handler": core_tools.open_workspace,
        },
        {
            "name": "a2f_query_doctype",
            "title": "Query ERPNext DocType",
            "description": (
                "Read-only, permission-enforced query on any Frappe/ERPNext DocType returning "
                "an A2UI v1.0 ErpRecordList or record detail surface."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "doctype": {"type": "string", "description": "Target Frappe DocType"},
                    "docname": {"type": "string", "description": "Optional specific document name"},
                    "filters": {"type": "object", "description": "Optional filter dictionary"},
                    "fields": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional fields to select",
                    },
                    "limit": {"type": "integer", "description": "Max records (1-100)", "default": 20},
                    "order_by": {"type": "string", "description": "Optional sort order"},
                },
                "required": ["doctype"],
                "additionalProperties": False,
            },
            "meta": {
                "ui": {"resourceUri": UI_SURFACE_URI},
            },
            "handler": core_tools.query_doctype,
        },
        {
            "name": "a2f_render_surface",
            "title": "Render Validated A2UI Surface",
            "description": (
                "Validate and permission-bounce an LLM-composed A2UI v1.0 surface against "
                "the Frappe Espresso catalog allowlist and user permissions."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "messages": {
                        "type": "array",
                        "items": {"type": "object"},
                        "description": "Full A2UI v1.0 message list",
                    },
                    "surfaceId": {"type": "string"},
                    "components": {"type": "array", "items": {"type": "object"}},
                    "dataModel": {"type": "object"},
                    "catalogId": {"type": "string"},
                },
                "additionalProperties": False,
            },
            "meta": {
                "ui": {"resourceUri": UI_SURFACE_URI},
            },
            "handler": core_tools.render_surface,
        },
        {
            "name": "a2f_inbox_analyze_invoice",
            "title": "Analyze Vendor Invoice (Document Inbox)",
            "description": (
                "Fuzzy-match extracted vendor invoice details against Supplier, Item, and open "
                "Purchase Orders, check duplicate bill_no, mint a write-gate token, and emit a Reconciliation Card."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "supplier": {"type": "string"},
                    "supplier_name": {"type": "string"},
                    "bill_no": {"type": "string"},
                    "bill_date": {"type": "string"},
                    "due_date": {"type": "string"},
                    "currency": {"type": "string"},
                    "company": {"type": "string"},
                    "purchase_order": {"type": "string"},
                    "raw_text": {"type": "string"},
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "item_code": {"type": "string"},
                                "item_name": {"type": "string"},
                                "description": {"type": "string"},
                                "qty": {"type": "number"},
                                "rate": {"type": "number"},
                                "uom": {"type": "string"},
                            },
                        },
                    },
                },
                "additionalProperties": False,
            },
            "meta": {
                "ui": {"resourceUri": UI_SURFACE_URI},
            },
            "handler": document_inbox.analyze_invoice,
        },
        {
            "name": "a2f_mfg_prepare_completion",
            "title": "Prepare Manufacturing Completion & BOM Backflush",
            "description": (
                "Resolve a Work Order, explode its BOM, apply natural-language scrap/consumption "
                "overrides, check Bin warehouse stock, mint a Stock Entry write-gate token, and emit a Backflush Card."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "work_order": {"type": "string"},
                    "item_code": {"type": "string", "description": "Finished good item code to resolve latest active Work Order when work_order is omitted"},
                    "completed_qty": {"type": "number"},
                    "fg_completed_qty": {"type": "number", "description": "Alias for completed_qty"},
                    "instruction": {"type": "string"},
                    "scrap_items": {"type": "array", "items": {"type": "object"}},
                    "extra_consumptions": {"type": "array", "items": {"type": "object"}},
                    "submit": {"type": "boolean", "default": False},
                },
                "additionalProperties": False,
            },
            "meta": {
                "ui": {"resourceUri": UI_SURFACE_URI},
            },
            "handler": mfg_backflush.prepare_completion,
        },
        {
            "name": "a2f_commit_action",
            "title": "Commit Write-Gated Action",
            "description": "App-only tool that atomically redeems a single-use write-gate token.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "token": {"type": "string"},
                    "overrides": {"type": "object"},
                },
                "required": ["token"],
                "additionalProperties": False,
            },
            "meta": {
                "ui": {
                    "resourceUri": UI_SURFACE_URI,
                    "visibility": ["app"],
                }
            },
            "handler": core_tools.commit_action,
        },
        {
            "name": "a2f_fetch_record_detail",
            "title": "Fetch Record Detail",
            "description": "App-only tool for hydrating full record details and paginated child tables.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "doctype": {"type": "string"},
                    "docname": {"type": "string"},
                    "child_field": {"type": "string"},
                    "offset": {"type": "integer", "default": 0},
                    "limit": {"type": "integer", "default": 50},
                },
                "required": ["doctype", "docname"],
                "additionalProperties": False,
            },
            "meta": {
                "ui": {
                    "resourceUri": UI_SURFACE_URI,
                    "visibility": ["app"],
                }
            },
            "handler": core_tools.fetch_record_detail,
        },
        {
            "name": "a2f_resolve_link",
            "title": "Resolve Link Field Options",
            "description": "App-only tool providing permission-checked Frappe Link field autocomplete.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "doctype": {"type": "string"},
                    "txt": {"type": "string", "default": ""},
                    "filters": {"type": "object"},
                    "limit": {"type": "integer", "default": 20},
                },
                "required": ["doctype"],
                "additionalProperties": False,
            },
            "meta": {
                "ui": {
                    "resourceUri": UI_SURFACE_URI,
                    "visibility": ["app"],
                }
            },
            "handler": core_tools.resolve_link,
        },
    ]


def get_tool(name: str) -> dict[str, Any] | None:
    """Lookup a registered tool definition by exact name."""
    for tool in get_tools():
        if tool["name"] == name:
            return tool
    return None
