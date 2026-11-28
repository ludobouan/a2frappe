"""Controller and settings helpers for A2Frappe Settings."""

from __future__ import annotations

import sys
from typing import Any

try:
    import frappe
    from frappe.model.document import Document
except ImportError:  # pragma: no cover - standalone test fallback
    frappe = None  # type: ignore[assignment]

    class Document:  # type: ignore[no-redef]
        pass


DEFAULT_SETTINGS: dict[str, Any] = {
    "enabled": 1,
    "write_gate_ttl_seconds": 600,
    "allow_direct_draft_creation": 0,
    "audit_logging_enabled": 1,
}


def _get_frappe():
    return frappe if frappe is not None else sys.modules.get("frappe")


class A2FrappeSettings(Document):
    """Single DocType storing global configuration for A2Frappe."""

    def validate(self) -> None:
        ttl = getattr(self, "write_gate_ttl_seconds", 600)
        if ttl is None or int(ttl) <= 0:
            frappe_mod = _get_frappe()
            message = "Write Gate TTL (Seconds) must be greater than 0."
            if frappe_mod is not None and hasattr(frappe_mod, "throw"):
                frappe_mod.throw(message)
            raise ValueError(message)


def get_a2frappe_settings() -> dict[str, Any]:
    """Return current A2Frappe Settings values with safe defaults when DB is unavailable."""
    frappe_mod = _get_frappe()
    if frappe_mod is None or not hasattr(frappe_mod, "get_cached_doc"):
        return dict(DEFAULT_SETTINGS)

    try:
        doc = frappe_mod.get_cached_doc("A2Frappe Settings")
        return {
            "enabled": int(getattr(doc, "enabled", DEFAULT_SETTINGS["enabled"]) or 0),
            "write_gate_ttl_seconds": int(
                getattr(doc, "write_gate_ttl_seconds", DEFAULT_SETTINGS["write_gate_ttl_seconds"])
                or DEFAULT_SETTINGS["write_gate_ttl_seconds"]
            ),
            "allow_direct_draft_creation": int(
                getattr(
                    doc,
                    "allow_direct_draft_creation",
                    DEFAULT_SETTINGS["allow_direct_draft_creation"],
                )
                or 0
            ),
            "audit_logging_enabled": int(
                getattr(doc, "audit_logging_enabled", DEFAULT_SETTINGS["audit_logging_enabled"]) or 0
            ),
        }
    except Exception:
        return dict(DEFAULT_SETTINGS)
