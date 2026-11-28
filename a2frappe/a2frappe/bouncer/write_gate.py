"""Strict single-use, user-bound, TTL-bound Write Gate for Frappe mutations."""

from __future__ import annotations

import copy
import hashlib
import json
import pickle
import secrets
import sys
import threading
import time
from typing import Any

from a2frappe.a2frappe.bouncer import a2ui_validator, schema_bouncer

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - standalone unit test fallback
    frappe = None  # type: ignore[assignment]


DEFAULT_TTL_SECONDS = 600
VALID_OPERATIONS = frozenset({"create_draft", "create_submitted", "update", "submit"})
PROTECTED_FIELDS = frozenset({"name", "owner", "creation", "modified", "modified_by", "docstatus", "amended_from", "doctype"})

_MEMORY_LOCK = threading.Lock()
_MEMORY_STORE: dict[str, dict[str, Any]] = {}

_LUA_GETDEL = """
local val = redis.call('GET', KEYS[1])
if val then
    redis.call('DEL', KEYS[1])
end
return val
"""


class WriteGateError(ValueError):
    """Raised when a write-gate token is missing, expired, replayed, or invalid."""


def reset_memory_store() -> None:
    """Clear the in-memory fallback token store (intended for unit tests)."""
    with _MEMORY_LOCK:
        _MEMORY_STORE.clear()


def _get_frappe() -> Any:
    if frappe is not None:
        return frappe
    return sys.modules.get("frappe")


def _cache_key(token: str) -> str:
    return f"a2f:wg:{token}"


def _canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def compute_payload_hash(payload: dict[str, Any]) -> str:
    """Compute SHA-256 hex digest of canonicalized document payload."""
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _get_settings_value(fieldname: str, default: Any) -> Any:
    fr = _get_frappe()
    if fr is None:
        return default
    db = getattr(fr, "db", None)
    if db is None:
        return default
    try:
        val = db.get_single_value("A2Frappe Settings", fieldname)
        return default if val is None else val
    except Exception:
        return default


def can_direct_draft_create(doctype: str, user: str | None = None) -> bool:
    """Check whether A2Frappe Settings allows direct Draft creation for this user."""
    enabled = bool(int(_get_settings_value("allow_direct_draft_creation", 0) or 0))
    if not enabled:
        return False
    return schema_bouncer.has_permission(doctype, ptype="create", user=user)


def _get_cache_backend() -> Any:
    fr = _get_frappe()
    if fr is None:
        return None
    cache_attr = getattr(fr, "cache", None)
    if cache_attr is None:
        return None
    # Frappe supports both `frappe.cache` object and `frappe.cache()` callable
    if callable(cache_attr) and not hasattr(cache_attr, "set_value"):
        return cache_attr()
    return cache_attr


def _decode_redis_raw(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, bytes):
        try:
            text = raw.decode("utf-8")
            return json.loads(text)
        except Exception:
            try:
                loaded = pickle.loads(raw)
                return loaded if isinstance(loaded, dict) else None
            except Exception:
                return None
    if isinstance(raw, str):
        try:
            loaded = json.loads(raw)
            return loaded if isinstance(loaded, dict) else None
        except Exception:
            return None
    return None


def _store_record(key: str, record: dict[str, Any], ttl_seconds: int) -> None:
    cache = _get_cache_backend()
    if cache is not None and hasattr(cache, "set_value"):
        cache.set_value(key, record, expires_in_sec=ttl_seconds)
        return
    with _MEMORY_LOCK:
        _MEMORY_STORE[key] = copy.deepcopy(record)


def _peek_record(key: str) -> dict[str, Any] | None:
    cache = _get_cache_backend()
    if cache is not None and hasattr(cache, "get_value"):
        try:
            raw = cache.get_value(key, use_local_cache=False)
        except TypeError:
            raw = cache.get_value(key)
        return _decode_redis_raw(raw)
    with _MEMORY_LOCK:
        val = _MEMORY_STORE.get(key)
        return copy.deepcopy(val) if val is not None else None


def _clear_local_cache_entry(cache: Any, key: str, redis_key: str) -> None:
    """Clear Frappe per-request/local cache entry after atomic Redis GETDEL/EVAL."""
    fr = _get_frappe()
    local = getattr(fr, "local", None) if fr is not None else None
    local_cache = getattr(local, "cache", None) if local is not None else None
    if isinstance(local_cache, dict):
        local_cache.pop(redis_key, None)
        local_cache.pop(key, None)
    if hasattr(cache, "delete_value"):
        try:
            cache.delete_value(key)
        except Exception:
            pass


def _atomic_pop_record(key: str) -> dict[str, Any] | None:
    """Atomically fetch and delete a token record from Redis or memory store."""
    cache = _get_cache_backend()
    if cache is not None:
        make_key = getattr(cache, "make_key", None)
        if callable(make_key):
            redis_key = make_key(key)
            if hasattr(cache, "getdel"):
                try:
                    raw = cache.getdel(redis_key)
                    _clear_local_cache_entry(cache, key, redis_key)
                    return _decode_redis_raw(raw)
                except Exception:
                    pass
            if hasattr(cache, "eval"):
                try:
                    raw = cache.eval(_LUA_GETDEL, 1, redis_key)
                    _clear_local_cache_entry(cache, key, redis_key)
                    return _decode_redis_raw(raw)
                except Exception:
                    pass

        if hasattr(cache, "get_value"):
            with _MEMORY_LOCK:
                raw = cache.get_value(key)
                if hasattr(cache, "delete_value"):
                    cache.delete_value(key)
                elif hasattr(cache, "delete_key"):
                    cache.delete_key(key)
                return _decode_redis_raw(raw)

    with _MEMORY_LOCK:
        val = _MEMORY_STORE.pop(key, None)
        return copy.deepcopy(val) if val is not None else None


def mint_token(
    user: str,
    doctype: str,
    operation: str,
    doc_payload: dict[str, Any],
    docname: str | None = None,
    ttl_seconds: int | None = None,
) -> dict[str, Any]:
    """Mint a single-use, user-bound, TTL-bound Write Gate token."""
    if not user or user == "Guest":
        raise PermissionError("Write-gate tokens cannot be minted for Guest or empty user")
    if operation not in VALID_OPERATIONS:
        raise WriteGateError(f"Unsupported write-gate operation: {operation!r}")
    if not isinstance(doc_payload, dict):
        raise WriteGateError("doc_payload must be a dictionary")
    if operation in ("update", "submit") and not docname:
        raise WriteGateError(f"Operation '{operation}' requires a target docname")

    resolved_ttl = ttl_seconds
    if resolved_ttl is None:
        resolved_ttl = int(_get_settings_value("write_gate_ttl_seconds", DEFAULT_TTL_SECONDS) or DEFAULT_TTL_SECONDS)
    resolved_ttl = max(1, int(resolved_ttl))

    now = time.time()
    expires_at = now + resolved_ttl
    normalized_payload = copy.deepcopy(doc_payload)
    payload_hash = compute_payload_hash(normalized_payload)
    token = secrets.token_urlsafe(32)

    record = {
        "token": token,
        "user": user,
        "doctype": doctype,
        "docname": docname,
        "operation": operation,
        "doc_payload": normalized_payload,
        "payload_hash": payload_hash,
        "created_at": now,
        "expires_at": expires_at,
    }
    _store_record(_cache_key(token), record, resolved_ttl)

    return {
        "token": token,
        "expires_at": expires_at,
        "payload_hash": payload_hash,
    }


def peek_token(token: str) -> dict[str, Any] | None:
    """Inspect a non-expired write-gate token without consuming it."""
    if not token or not isinstance(token, str):
        return None
    record = _peek_record(_cache_key(token))
    if not record:
        return None
    if float(record.get("expires_at", 0)) <= time.time():
        return None
    return record


def _apply_permitted_overrides(
    doctype: str,
    base_payload: dict[str, Any],
    overrides: dict[str, Any] | None,
    user: str,
) -> dict[str, Any]:
    """Apply user-supplied UI overrides only for fields the user may write."""
    merged = copy.deepcopy(base_payload)
    if not overrides:
        return merged
    if not isinstance(overrides, dict):
        raise WriteGateError("overrides must be a dictionary")

    write_schema = schema_bouncer.get_permitted_schema(doctype, user=user, ptype="write")
    if not write_schema["permitted"]:
        # Fallback to create schema for new drafts
        write_schema = schema_bouncer.get_permitted_schema(doctype, user=user, ptype="create")
    if not write_schema["permitted"]:
        raise schema_bouncer._permission_error(
            f"User '{user}' lacks write/create permission on '{doctype}'"
        )

    allowed_write_fields = set(write_schema["permitted_fieldnames"]) - PROTECTED_FIELDS
    table_targets = {
        f["fieldname"]: str(f["options"])
        for f in write_schema.get("fields", [])
        if f.get("fieldtype") == "Table" and f.get("options")
    }

    for fieldname, value in overrides.items():
        if fieldname in PROTECTED_FIELDS:
            raise schema_bouncer._permission_error(
                f"Protected field '{fieldname}' cannot be overridden via write-gate"
            )
        if allowed_write_fields and fieldname not in allowed_write_fields:
            raise schema_bouncer._permission_error(
                f"User '{user}' is not permitted to override field '{fieldname}' on '{doctype}'"
            )

        if fieldname in table_targets and isinstance(value, list):
            child_dt = table_targets[fieldname]
            child_schema = schema_bouncer.get_permitted_schema(
                child_dt, user=user, ptype="write", parenttype=doctype
            )
            child_allowed = set(child_schema["permitted_fieldnames"]) - PROTECTED_FIELDS
            cleaned_rows = []
            for row in value:
                if not isinstance(row, dict):
                    continue
                if child_allowed:
                    cleaned_rows.append(
                        {
                            ck: cv
                            for ck, cv in row.items()
                            if ck in child_allowed or ck == "name"
                        }
                    )
                else:
                    cleaned_rows.append(
                        {ck: cv for ck, cv in row.items() if ck not in PROTECTED_FIELDS}
                    )
            merged[fieldname] = cleaned_rows
        else:
            merged[fieldname] = copy.deepcopy(value)

    return merged


def _record_audit_log(
    user: str,
    tool_name: str,
    doctype_name: str,
    docname: str | None,
    status: str,
    details: str,
) -> None:
    """Safely record an audit log entry without committing inside hooks."""
    fr = _get_frappe()
    if fr is None:
        return
    enabled = bool(int(_get_settings_value("audit_logging_enabled", 1) or 0))
    if not enabled:
        return
    try:
        if hasattr(fr, "get_doc"):
            log_doc = fr.get_doc(
                {
                    "doctype": "A2Frappe Audit Log",
                    "user": user,
                    "tool_name": tool_name,
                    "doctype_name": doctype_name,
                    "docname": docname or "",
                    "status": status,
                    "details": details[:1000],
                }
            )
            if hasattr(log_doc, "insert"):
                log_doc.insert(ignore_permissions=True)
    except Exception:
        pass


def _build_commit_surface(doctype: str, docname: str, docstatus: int, operation: str, user: str) -> list[dict[str, Any]]:
    status_label = "Submitted" if docstatus == 1 else "Draft"
    surface_id = f"commit-{doctype.lower().replace(' ', '-')}-{docname}"
    components = [
        {
            "id": "root",
            "component": "Column",
            "children": ["banner", "preview"],
        },
        {
            "id": "banner",
            "component": "ErpStatusBanner",
            "severity": "success",
            "title": f"{doctype} {docname} ({status_label})",
            "message": f"Successfully executed '{operation}' as {user}.",
        },
        {
            "id": "preview",
            "component": "ErpPrintPreview",
            "doctype": doctype,
            "docname": docname,
            "header": {"@path": "/header"},
            "lines": {"@path": "/lines"},
            "totals": {"@path": "/totals"},
        },
    ]
    data_model = {
        "header": {"name": docname, "docstatus": docstatus},
        "lines": [],
        "totals": {"docstatus": status_label},
    }
    envelope = a2ui_validator.build_surface_envelope(surface_id, components, data_model)
    return a2ui_validator.validate_and_bounce_surface(envelope, user=user)


def consume_and_commit(
    token: str,
    user: str,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Atomically consume a write-gate token, verify permissions, and commit the Frappe doc."""
    if not token or not isinstance(token, str):
        raise WriteGateError("Missing write-gate token")
    if not user or user == "Guest":
        raise PermissionError("Authenticated user required to commit write-gate action")

    record = _atomic_pop_record(_cache_key(token))
    if not record:
        raise WriteGateError("Write-gate token is invalid, already consumed, or expired")

    if float(record.get("expires_at", 0)) <= time.time():
        raise WriteGateError("Write-gate token has expired")

    if record.get("user") != user:
        raise schema_bouncer._permission_error(
            f"Write-gate token belongs to '{record.get('user')}', not '{user}'"
        )

    doctype = str(record["doctype"])
    docname = record.get("docname")
    operation = str(record["operation"])

    # Re-check permissions at commit time
    if operation == "create_draft":
        schema_bouncer.ensure_permission(doctype, ptype="create", user=user)
    elif operation == "create_submitted":
        schema_bouncer.ensure_permission(doctype, ptype="create", user=user)
        schema_bouncer.ensure_permission(doctype, ptype="submit", user=user)
    elif operation == "update":
        schema_bouncer.ensure_permission(doctype, ptype="write", user=user)
    elif operation == "submit":
        schema_bouncer.ensure_permission(doctype, ptype="submit", user=user)
    else:
        raise WriteGateError(f"Unsupported operation: {operation!r}")

    final_payload = _apply_permitted_overrides(
        doctype=doctype,
        base_payload=record.get("doc_payload") or {},
        overrides=overrides,
        user=user,
    )

    fr = _get_frappe()
    if fr is None:
        raise RuntimeError("Frappe framework is not initialized")

    if operation in ("create_draft", "create_submitted"):
        doc_dict = {"doctype": doctype, **final_payload}
        doc = fr.get_doc(doc_dict)
        doc.insert()
        if operation == "create_submitted":
            doc.submit()
    elif operation == "update":
        doc = fr.get_doc(doctype, docname)
        schema_bouncer.ensure_permission(doctype, ptype="write", user=user, doc=doc)
        doc.update(final_payload)
        doc.save()
    elif operation == "submit":
        doc = fr.get_doc(doctype, docname)
        schema_bouncer.ensure_permission(doctype, ptype="submit", user=user, doc=doc)
        if final_payload:
            doc.update(final_payload)
        doc.submit()

    committed_name = getattr(doc, "name", docname) or ""
    committed_status = int(getattr(doc, "docstatus", 1 if operation in ("create_submitted", "submit") else 0))

    _record_audit_log(
        user=user,
        tool_name="a2f_commit_action",
        doctype_name=doctype,
        docname=committed_name,
        status="success",
        details=f"Committed {operation} (payload_hash={record.get('payload_hash')})",
    )

    surface = _build_commit_surface(
        doctype=doctype,
        docname=committed_name,
        docstatus=committed_status,
        operation=operation,
        user=user,
    )

    return {
        "ok": True,
        "doctype": doctype,
        "docname": committed_name,
        "docstatus": committed_status,
        "surface": surface,
    }
