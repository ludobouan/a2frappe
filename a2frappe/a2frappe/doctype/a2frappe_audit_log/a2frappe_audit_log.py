"""Controller and safe audit logging helper for A2Frappe Audit Log."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from typing import Any

from a2frappe.a2frappe.doctype.a2frappe_settings.a2frappe_settings import (
    get_a2frappe_settings,
)

try:
    import frappe
    from frappe.model.document import Document
except ImportError:  # pragma: no cover - standalone test fallback
    frappe = None  # type: ignore[assignment]

    class Document:  # type: ignore[no-redef]
        pass


def _get_frappe():
    return frappe if frappe is not None else sys.modules.get("frappe")


class A2FrappeAuditLog(Document):
    """Immutable audit log entry for MCP tool calls and permission checks."""

    def before_insert(self) -> None:
        if not getattr(self, "timestamp", None):
            self.timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def record_audit_log(
    *,
    user: str,
    tool_name: str,
    status: str = "success",
    doctype_name: str | None = None,
    docname: str | None = None,
    details: Any = None,
) -> bool:
    """Persist an A2Frappe Audit Log record safely without calling frappe.db.commit().

    Returns True if a record was inserted, False if skipped (disabled or no DB).
    """
    settings = get_a2frappe_settings()
    if not settings.get("audit_logging_enabled", 1):
        return False

    frappe_mod = _get_frappe()
    if frappe_mod is None or not hasattr(frappe_mod, "get_doc"):
        return False

    if details is None:
        serialized_details = ""
    elif isinstance(details, str):
        serialized_details = details
    else:
        try:
            serialized_details = json.dumps(details, default=str)
        except Exception:
            serialized_details = str(details)

    normalized_status = status if status in {"success", "denied", "error"} else "error"
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    try:
        doc = frappe_mod.get_doc(
            {
                "doctype": "A2Frappe Audit Log",
                "user": user or "Guest",
                "tool_name": tool_name,
                "doctype_name": doctype_name or "",
                "docname": docname or "",
                "status": normalized_status,
                "timestamp": timestamp,
                "details": serialized_details,
            }
        )
        doc.insert(ignore_permissions=True)
        return True
    except Exception:
        return False
