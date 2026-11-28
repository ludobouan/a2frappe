"""Frappe schema and permission bouncer for A2UI surfaces and MCP tools."""

from __future__ import annotations

import sys
from typing import Any

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - standalone unit test fallback
    frappe = None  # type: ignore[assignment]


STANDARD_READABLE_FIELDS = frozenset({"name", "docstatus"})
LINK_SEARCH_LIMIT_MAX = 100


def _get_frappe() -> Any:
    """Return the active frappe module, supporting runtime test injection."""
    if frappe is not None:
        return frappe
    mod = sys.modules.get("frappe")
    if mod is None:
        raise RuntimeError("Frappe framework is not initialized")
    return mod


def _permission_error(message: str) -> PermissionError:
    """Return a Frappe PermissionError when available, else Python PermissionError."""
    try:
        fr = _get_frappe()
        perm_cls = getattr(fr, "PermissionError", None)
        if isinstance(perm_cls, type) and issubclass(perm_cls, Exception):
            return perm_cls(message)
    except RuntimeError:
        pass
    return PermissionError(message)


def resolve_user(user: str | None = None) -> str:
    """Resolve explicit user or fall back to frappe.session.user."""
    if user:
        return user
    fr = _get_frappe()
    session = getattr(fr, "session", None)
    session_user = getattr(session, "user", None)
    return session_user or "Guest"


def has_permission(
    doctype: str,
    ptype: str = "read",
    user: str | None = None,
    doc: Any = None,
) -> bool:
    """Check Frappe DocType/document permission for a given user."""
    fr = _get_frappe()
    resolved_user = resolve_user(user)
    if resolved_user == "Guest":
        return False
    if doc is not None:
        return bool(fr.has_permission(doctype, ptype=ptype, doc=doc, user=resolved_user))
    return bool(fr.has_permission(doctype, ptype=ptype, user=resolved_user))


def ensure_permission(
    doctype: str,
    ptype: str = "read",
    user: str | None = None,
    doc: Any = None,
) -> None:
    """Raise PermissionError if user lacks the requested DocType permission."""
    resolved_user = resolve_user(user)
    if not has_permission(doctype, ptype=ptype, user=resolved_user, doc=doc):
        raise _permission_error(
            f"User '{resolved_user}' does not have '{ptype}' permission on '{doctype}'"
        )


def _call_get_permitted_fieldnames(
    meta: Any,
    doctype: str,
    ptype: str,
    user: str,
    parenttype: str | None = None,
) -> list[str]:
    """Call meta.get_permitted_fieldnames across Frappe v15/v16 signatures."""
    fn = getattr(meta, "get_permitted_fieldnames", None)
    if not callable(fn):
        fields = getattr(meta, "fields", []) or []
        return [getattr(df, "fieldname", None) for df in fields if getattr(df, "fieldname", None)]

    kwargs: dict[str, Any] = {"permission_type": ptype, "user": user}
    if parenttype:
        kwargs["parenttype"] = parenttype
    try:
        result = fn(**kwargs)
    except TypeError:
        try:
            result = fn(permission_type=ptype, user=user)
        except TypeError:
            try:
                result = fn(ptype, user)
            except TypeError:
                result = fn()
    if isinstance(result, (list, tuple, set)):
        return list(result)
    fields = getattr(meta, "fields", []) or []
    return [getattr(df, "fieldname", None) for df in fields if getattr(df, "fieldname", None)]


def _call_get_permlevel_access(
    meta: Any,
    ptype: str,
    user: str,
    parenttype: str | None = None,
) -> list[int]:
    """Call meta.get_permlevel_access across Frappe signatures."""
    fn = getattr(meta, "get_permlevel_access", None)
    if not callable(fn):
        return [0]

    kwargs: dict[str, Any] = {"permission_type": ptype, "user": user}
    if parenttype:
        kwargs["parenttype"] = parenttype
    try:
        result = fn(**kwargs)
    except TypeError:
        try:
            result = fn(permission_type=ptype, user=user)
        except TypeError:
            try:
                result = fn(ptype, user)
            except TypeError:
                result = fn()
    if not isinstance(result, (list, tuple, set)):
        return [0]
    return [int(level) for level in result]


def get_permitted_schema(
    doctype: str,
    user: str | None = None,
    ptype: str = "read",
    parenttype: str | None = None,
) -> dict[str, Any]:
    """Return permitted fields, permlevels, and capability flags for a DocType.

    Uses ``frappe.has_permission()``, ``frappe.get_meta()``,
    ``meta.get_permitted_fieldnames()``, and ``meta.get_permlevel_access()``.
    """
    fr = _get_frappe()
    resolved_user = resolve_user(user)

    perm_check_doctype = parenttype or doctype
    if not has_permission(perm_check_doctype, ptype=ptype, user=resolved_user):
        return {
            "doctype": doctype,
            "user": resolved_user,
            "ptype": ptype,
            "permitted": False,
            "permissions": {
                "read": False,
                "write": False,
                "create": False,
                "submit": False,
            },
            "permlevels": [],
            "permitted_fieldnames": [],
            "fields": [],
            "title_field": None,
        }

    meta = fr.get_meta(doctype)
    permlevels = _call_get_permlevel_access(meta, ptype=ptype, user=resolved_user, parenttype=parenttype)
    if not permlevels:
        return {
            "doctype": doctype,
            "user": resolved_user,
            "ptype": ptype,
            "permitted": False,
            "permissions": {
                "read": False,
                "write": False,
                "create": False,
                "submit": False,
            },
            "permlevels": [],
            "permitted_fieldnames": [],
            "fields": [],
            "title_field": None,
        }
    allowed_levels = set(permlevels)

    permitted_names_raw = _call_get_permitted_fieldnames(
        meta, doctype=doctype, ptype=ptype, user=resolved_user, parenttype=parenttype
    )
    permitted_set = set(permitted_names_raw)

    # Belt-and-suspenders permlevel filtering against meta.fields
    meta_fields = getattr(meta, "fields", []) or []
    field_permlevels: dict[str, int] = {}
    fields_out: list[dict[str, Any]] = []
    for df in meta_fields:
        fieldname = getattr(df, "fieldname", None)
        if not fieldname:
            continue
        level = int(getattr(df, "permlevel", 0) or 0)
        field_permlevels[fieldname] = level
        if fieldname in permitted_set and level in allowed_levels:
            fields_out.append(
                {
                    "fieldname": fieldname,
                    "fieldtype": getattr(df, "fieldtype", "Data"),
                    "label": getattr(df, "label", fieldname) or fieldname,
                    "options": getattr(df, "options", None),
                    "reqd": bool(getattr(df, "reqd", 0)),
                    "read_only": bool(getattr(df, "read_only", 0)),
                    "permlevel": level,
                    "hidden": bool(getattr(df, "hidden", 0)),
                }
            )

    filtered_fieldnames = [
        fn
        for fn in permitted_names_raw
        if fn not in field_permlevels or field_permlevels[fn] in allowed_levels
    ]

    permissions = {
        "read": has_permission(perm_check_doctype, ptype="read", user=resolved_user),
        "write": has_permission(perm_check_doctype, ptype="write", user=resolved_user),
        "create": has_permission(perm_check_doctype, ptype="create", user=resolved_user),
        "submit": has_permission(perm_check_doctype, ptype="submit", user=resolved_user),
    }

    return {
        "doctype": doctype,
        "user": resolved_user,
        "ptype": ptype,
        "permitted": True,
        "permissions": permissions,
        "permlevels": permlevels,
        "permitted_fieldnames": filtered_fieldnames,
        "fields": fields_out,
        "title_field": getattr(meta, "title_field", None),
    }


def filter_record_fields(
    doctype: str,
    record: dict[str, Any],
    user: str | None = None,
    ptype: str = "read",
    parenttype: str | None = None,
) -> dict[str, Any]:
    """Strip unauthorized fields (and child table fields) from a record dict."""
    if not isinstance(record, dict):
        return {}

    resolved_user = resolve_user(user)
    schema = get_permitted_schema(doctype, user=resolved_user, ptype=ptype, parenttype=parenttype)
    if not schema["permitted"]:
        raise _permission_error(
            f"User '{resolved_user}' does not have '{ptype}' permission on '{parenttype or doctype}'"
        )

    allowed = set(schema["permitted_fieldnames"])
    if ptype == "read":
        allowed |= STANDARD_READABLE_FIELDS

    table_targets: dict[str, str] = {}
    for field_info in schema["fields"]:
        if field_info.get("fieldtype") == "Table" and field_info.get("options"):
            table_targets[field_info["fieldname"]] = str(field_info["options"])

    filtered: dict[str, Any] = {}
    for key, value in record.items():
        if key not in allowed:
            continue
        if key in table_targets and isinstance(value, list):
            child_dt = table_targets[key]
            filtered[key] = [
                filter_record_fields(
                    child_dt,
                    row,
                    user=resolved_user,
                    ptype=ptype,
                    parenttype=doctype,
                )
                if isinstance(row, dict)
                else row
                for row in value
            ]
        else:
            filtered[key] = value
    return filtered


def resolve_link_options(
    doctype: str,
    txt: str = "",
    filters: dict[str, Any] | None = None,
    limit: int = 20,
    user: str | None = None,
) -> list[dict[str, Any]]:
    """Return permission-checked Link field autocomplete options for a DocType."""
    fr = _get_frappe()
    resolved_user = resolve_user(user)

    if not (
        has_permission(doctype, ptype="read", user=resolved_user)
        or has_permission(doctype, ptype="select", user=resolved_user)
    ):
        raise _permission_error(
            f"User '{resolved_user}' does not have 'read' or 'select' permission on '{doctype}'"
        )

    schema = get_permitted_schema(doctype, user=resolved_user, ptype="read")
    if not schema["permitted"]:
        # User only has 'select' permission: expose minimal name-only schema
        permitted_fields = {"name"}
        title_field = None
    else:
        permitted_fields = set(schema["permitted_fieldnames"]) | {"name"}
        title_field = schema.get("title_field")
        if title_field and title_field not in permitted_fields:
            title_field = None

    query_fields = ["name"]
    if title_field and title_field != "name":
        query_fields.append(title_field)

    safe_limit = max(1, min(int(limit or 20), LINK_SEARCH_LIMIT_MAX))
    safe_filters: dict[str, Any] = {}
    if isinstance(filters, dict):
        for fk, fv in filters.items():
            if fk in permitted_fields:
                safe_filters[fk] = fv

    or_filters = None
    cleaned_txt = (txt or "").strip()
    if cleaned_txt:
        like_expr = ["like", f"%{cleaned_txt}%"]
        or_filters = [["name", *like_expr]]
        if title_field and title_field != "name":
            or_filters.append([title_field, *like_expr])

    list_kwargs: dict[str, Any] = {
        "fields": query_fields,
        "filters": safe_filters,
        "limit_page_length": safe_limit,
    }
    if or_filters:
        list_kwargs["or_filters"] = or_filters

    rows = fr.get_list(doctype, **list_kwargs) or []
    options: list[dict[str, Any]] = []
    for row in rows:
        if isinstance(row, dict):
            name_val = row.get("name")
            label_val = row.get(title_field) if title_field else None
        else:
            name_val = getattr(row, "name", None)
            label_val = getattr(row, title_field, None) if title_field else None
        if not name_val:
            continue
        options.append(
            {
                "value": str(name_val),
                "label": str(label_val or name_val),
                "description": str(name_val) if label_val and label_val != name_val else "",
            }
        )
    return options
