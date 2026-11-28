"""A2UI v1.0 surface validator and permission bouncer."""

from __future__ import annotations

import copy
import re
from typing import Any

from a2frappe.a2frappe.bouncer import schema_bouncer

CATALOG_ERP_V1 = "https://a2frappe.org/catalogs/erpnext/v1/catalog.json"
CATALOG_BASIC_V1 = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"
A2UI_VERSION = "1.0"

ERP_COMPONENTS = frozenset(
    {
        "ErpField",
        "ErpChildTable",
        "ErpRecordList",
        "ErpMatchRow",
        "ErpActionBar",
        "ErpDiffView",
        "ErpKpiCard",
        "ErpStatusBanner",
        "ErpChart",
        "ErpKanban",
        "ErpTimeline",
        "ErpPrintPreview",
    }
)

BASIC_COMPONENTS = frozenset(
    {
        "Row",
        "Column",
        "List",
        "Card",
        "Tabs",
        "Modal",
        "Divider",
        "Text",
        "Image",
        "Icon",
        "Button",
        "TextField",
        "CheckBox",
        "ChoicePicker",
        "Slider",
        "DateTimeInput",
    }
)

ALLOWED_COMPONENTS = ERP_COMPONENTS | BASIC_COMPONENTS
ALLOWED_CATALOGS = frozenset({CATALOG_ERP_V1, CATALOG_BASIC_V1})
ALLOWED_MESSAGE_KEYS = frozenset(
    {"createSurface", "updateComponents", "updateDataModel", "deleteSurface"}
)

_DANGEROUS_URL_RE = re.compile(
    r"^(javascript|vbscript|data:text/html|data:application/xhtml\+xml|data:image/svg\+xml)\b",
    re.IGNORECASE,
)
_CONTROL_WS_RE = re.compile(r"[\x00-\x20]+")
_URL_PROP_KEYS = frozenset({"url", "src", "href", "uri", "image", "imageUrl", "targetUrl"})
_CONTAINER_CHILD_KEYS = ("children", "child", "content", "header", "footer", "actions")


class A2UIValidationError(ValueError):
    """Raised when an A2UI v1.0 surface violates schema, catalog, or security rules."""


def _is_unsafe_url(value: str) -> bool:
    normalized = _CONTROL_WS_RE.sub("", value).strip()
    if not normalized:
        return False
    if _DANGEROUS_URL_RE.match(normalized):
        return True
    lower = normalized.lower()
    if lower.startswith("javascript:") or lower.startswith("vbscript:"):
        return True
    if lower.startswith("data:") and "text/html" in lower[:40]:
        return True
    return False


def _validate_path_pointer(pointer: str) -> None:
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise A2UIValidationError(f"Invalid @path pointer: {pointer!r}")
    for segment in pointer.split("/")[1:]:
        if segment == "..":
            raise A2UIValidationError(f"Path traversal not allowed in @path pointer: {pointer!r}")


def _scan_value_security(value: Any, key_hint: str | None = None) -> None:
    """Recursively validate URLs, @path pointers, and @call directives."""
    if isinstance(value, str):
        if _is_unsafe_url(value):
            raise A2UIValidationError(f"Unsafe URL rejected: {value!r}")
        if key_hint in _URL_PROP_KEYS:
            normalized = _CONTROL_WS_RE.sub("", value).strip().lower()
            if ":" in normalized and not normalized.startswith(("https://", "http://", "/")):
                # Allow safe non-HTML data URIs like data:image/png;base64,...
                if not normalized.startswith(("data:image/png", "data:image/jpeg", "data:image/webp")):
                    raise A2UIValidationError(f"Unsupported URL scheme in '{key_hint}': {value!r}")
        return

    if isinstance(value, list):
        for item in value:
            _scan_value_security(item, key_hint=key_hint)
        return

    if isinstance(value, dict):
        if "@path" in value:
            _validate_path_pointer(value["@path"])
        if "@call" in value:
            call_name = value.get("@call")
            if not isinstance(call_name, str) or not call_name.strip():
                raise A2UIValidationError("Invalid @call directive")
            args = value.get("args")
            if call_name == "openUrl" and isinstance(args, dict):
                target = args.get("url")
                if isinstance(target, str) and _is_unsafe_url(target):
                    raise A2UIValidationError(f"Unsafe openUrl target rejected: {target!r}")
        for k, v in value.items():
            _scan_value_security(v, key_hint=k)


def _extract_bound_path(prop: Any) -> str | None:
    if isinstance(prop, dict) and isinstance(prop.get("@path"), str):
        return prop["@path"]
    return None


def _strip_removed_component_ids(components: list[dict[str, Any]], removed_ids: set[str]) -> None:
    """Remove references to stripped component IDs from container props."""
    if not removed_ids:
        return
    for comp in components:
        for key in _CONTAINER_CHILD_KEYS:
            val = comp.get(key)
            if isinstance(val, list):
                comp[key] = [item for item in val if not (isinstance(item, str) and item in removed_ids)]
            elif isinstance(val, str) and val in removed_ids:
                comp.pop(key, None)
        tabs = comp.get("tabs")
        if isinstance(tabs, list):
            for tab in tabs:
                if isinstance(tab, dict) and tab.get("child") in removed_ids:
                    tab.pop("child", None)


def _bounce_component(
    comp: dict[str, Any],
    user: str | None,
    schema_cache: dict[str, dict[str, Any]],
    path_doctypes: dict[str, tuple[str, str | None]],
) -> dict[str, Any] | None:
    """Validate and permission-bounce a single A2UI component node.

    Returns the bounced component dict, or None if the component must be stripped.
    """
    if not isinstance(comp, dict):
        raise A2UIValidationError("Component entry must be a JSON object")

    comp_id = comp.get("id")
    comp_type = comp.get("component")
    if not isinstance(comp_id, str) or not comp_id.strip():
        raise A2UIValidationError("Component is missing non-empty 'id'")
    if not isinstance(comp_type, str) or comp_type not in ALLOWED_COMPONENTS:
        raise A2UIValidationError(f"Component type {comp_type!r} is not in the A2UI allowlist")

    catalog_override = comp.get("catalogId") if "catalogId" in comp else comp.get("@catalogId")
    if catalog_override is not None and catalog_override not in ALLOWED_CATALOGS:
        raise A2UIValidationError(f"Unknown component catalogId: {catalog_override!r}")

    _scan_value_security(comp)

    bounced = copy.deepcopy(comp)

    def _get_schema(dt: str, parenttype: str | None = None) -> dict[str, Any]:
        cache_key = f"{parenttype or ''}::{dt}"
        if cache_key not in schema_cache:
            schema_cache[cache_key] = schema_bouncer.get_permitted_schema(
                dt, user=user, ptype="read", parenttype=parenttype
            )
        schema = schema_cache[cache_key]
        if not schema["permitted"]:
            raise PermissionError(
                f"User '{schema['user']}' is not permitted to read DocType '{parenttype or dt}'"
            )
        return schema

    doctype = bounced.get("doctype")
    if comp_type == "ErpField" and isinstance(doctype, str):
        schema = _get_schema(doctype)
        permitted = set(schema["permitted_fieldnames"]) | schema_bouncer.STANDARD_READABLE_FIELDS
        fieldname = bounced.get("fieldname")
        if isinstance(fieldname, str) and fieldname not in permitted:
            return None
        # Force readOnly when user lacks write permission on DocType or field permlevel
        if not schema["permissions"].get("write"):
            bounced["readOnly"] = True
        elif isinstance(fieldname, str):
            write_schema = schema_bouncer.get_permitted_schema(doctype, user=user, ptype="write")
            if fieldname not in set(write_schema["permitted_fieldnames"]):
                bounced["readOnly"] = True

    elif comp_type == "ErpRecordList" and isinstance(doctype, str):
        schema = _get_schema(doctype)
        permitted = set(schema["permitted_fieldnames"]) | schema_bouncer.STANDARD_READABLE_FIELDS
        if isinstance(bounced.get("columns"), list):
            bounced["columns"] = _filter_columns(bounced["columns"], permitted)
        rows_path = _extract_bound_path(bounced.get("rows"))
        if rows_path:
            path_doctypes[rows_path] = (doctype, None)

    elif comp_type == "ErpChildTable":
        parent_dt = bounced.get("parentDoctype") or bounced.get("doctype")
        child_dt = bounced.get("childDoctype")
        if isinstance(parent_dt, str):
            parent_schema = _get_schema(parent_dt)
            parent_permitted = set(parent_schema["permitted_fieldnames"])
            table_field = bounced.get("fieldname")
            if isinstance(table_field, str) and parent_permitted and table_field not in parent_permitted:
                return None
            if not parent_schema["permissions"].get("write"):
                bounced["readOnly"] = True

        target_dt = child_dt if isinstance(child_dt, str) else parent_dt
        resolved_parent = parent_dt if isinstance(parent_dt, str) and target_dt != parent_dt else None
        if isinstance(target_dt, str):
            child_schema = _get_schema(
                target_dt,
                parenttype=resolved_parent,
            )
            child_permitted = set(child_schema["permitted_fieldnames"]) | schema_bouncer.STANDARD_READABLE_FIELDS
            if isinstance(bounced.get("columns"), list):
                bounced["columns"] = _filter_columns(bounced["columns"], child_permitted)
            rows_path = _extract_bound_path(bounced.get("rows"))
            if rows_path:
                path_doctypes[rows_path] = (target_dt, resolved_parent)

    elif comp_type == "ErpMatchRow":
        matched_dt = bounced.get("matchedDoctype") or doctype
        if isinstance(matched_dt, str):
            if not (
                schema_bouncer.has_permission(matched_dt, ptype="read", user=user)
                or schema_bouncer.has_permission(matched_dt, ptype="select", user=user)
            ):
                resolved = schema_bouncer.resolve_user(user)
                raise PermissionError(
                    f"User '{resolved}' is not permitted to read or select DocType '{matched_dt}'"
                )

    elif comp_type == "ErpKanban" and isinstance(doctype, str):
        schema = _get_schema(doctype)
        permitted = set(schema["permitted_fieldnames"]) | schema_bouncer.STANDARD_READABLE_FIELDS
        group_field = bounced.get("groupField")
        if isinstance(group_field, str) and group_field not in permitted:
            raise PermissionError(
                f"Field '{group_field}' on '{doctype}' is not permitted for user"
            )
        cards_path = _extract_bound_path(bounced.get("cards"))
        if cards_path:
            path_doctypes[cards_path] = (doctype, None)

    elif comp_type == "ErpPrintPreview" and isinstance(doctype, str):
        _get_schema(doctype)
        header_path = _extract_bound_path(bounced.get("header"))
        if header_path:
            path_doctypes[header_path] = (doctype, None)

    elif comp_type == "ErpActionBar" and isinstance(doctype, str):
        schema = _get_schema(doctype)
        perms = schema["permissions"]
        actions = bounced.get("actions")
        if isinstance(actions, list):
            filtered_actions = []
            for act in actions:
                if not isinstance(act, dict):
                    continue
                req_perm = act.get("requiredPermission")
                if req_perm and not perms.get(req_perm, False):
                    continue
                filtered_actions.append(act)
            bounced["actions"] = filtered_actions

    return bounced


def _filter_columns(columns: list[Any], permitted: set[str]) -> list[Any]:
    kept: list[Any] = []
    for col in columns:
        if isinstance(col, str):
            if col in permitted:
                kept.append(col)
        elif isinstance(col, dict):
            fn = col.get("fieldname") or col.get("field") or col.get("key")
            if not fn or fn in permitted:
                kept.append(col)
    return kept


def _bounce_component_list(
    raw_components: list[Any],
    user: str | None,
    schema_cache: dict[str, dict[str, Any]],
    path_doctypes: dict[str, tuple[str, str | None]],
) -> list[dict[str, Any]]:
    seen_ids: set[str] = set()
    kept_components: list[dict[str, Any]] = []
    removed_ids: set[str] = set()

    for comp in raw_components:
        if isinstance(comp, dict) and isinstance(comp.get("id"), str):
            cid = comp["id"]
            if cid in seen_ids:
                raise A2UIValidationError(f"Duplicate component id {cid!r}")
            seen_ids.add(cid)

        bounced_comp = _bounce_component(comp, user, schema_cache, path_doctypes)
        if bounced_comp is None:
            removed_ids.add(comp["id"])
        else:
            kept_components.append(bounced_comp)

    _strip_removed_component_ids(kept_components, removed_ids)
    return kept_components


def _bounce_data_model_value(
    value: Any,
    base_path: str,
    path_doctypes: dict[str, tuple[str, str | None]],
    user: str | None,
) -> Any:
    """Filter data model records bound to DocTypes via schema_bouncer."""
    _scan_value_security(value)

    def _walk(node: Any, current_path: str) -> Any:
        bound_spec = path_doctypes.get(current_path)
        if bound_spec:
            bound_dt, parent_dt = bound_spec
            if isinstance(node, list):
                return [
                    schema_bouncer.filter_record_fields(
                        bound_dt, row, user=user, ptype="read", parenttype=parent_dt
                    )
                    if isinstance(row, dict)
                    else row
                    for row in node
                ]
            if isinstance(node, dict):
                return schema_bouncer.filter_record_fields(
                    bound_dt, node, user=user, ptype="read", parenttype=parent_dt
                )

        if isinstance(node, dict):
            out: dict[str, Any] = {}
            for k, v in node.items():
                child_path = f"{current_path.rstrip('/')}/{k}" if current_path != "/" else f"/{k}"
                out[k] = _walk(v, child_path)
            return out
        return node

    return _walk(value, base_path or "/")


def validate_and_bounce_surface(
    messages: list[dict[str, Any]],
    user: str | None = None,
) -> list[dict[str, Any]]:
    """Validate an A2UI v1.0 message list and bounce it through Frappe permissions."""
    if not isinstance(messages, list) or not messages:
        raise A2UIValidationError("Surface messages must be a non-empty list")

    schema_cache: dict[str, dict[str, Any]] = {}
    path_doctypes: dict[str, tuple[str, str | None]] = {}
    bounced_messages: list[dict[str, Any]] = []

    for msg in messages:
        if not isinstance(msg, dict):
            raise A2UIValidationError("Each A2UI message must be a JSON object")

        version = msg.get("version")
        if version != A2UI_VERSION:
            raise A2UIValidationError(
                f"Unsupported A2UI version {version!r}; expected {A2UI_VERSION!r}"
            )

        present_keys = [k for k in msg.keys() if k != "version"]
        if len(present_keys) != 1 or present_keys[0] not in ALLOWED_MESSAGE_KEYS:
            raise A2UIValidationError(
                f"A2UI message must contain exactly one valid action key, got {present_keys!r}"
            )

        msg_type = present_keys[0]
        payload = msg[msg_type]
        if not isinstance(payload, dict):
            raise A2UIValidationError(f"Message '{msg_type}' payload must be an object")

        surface_id = payload.get("surfaceId")
        if not isinstance(surface_id, str) or not surface_id.strip():
            raise A2UIValidationError(f"Message '{msg_type}' requires a non-empty surfaceId")

        if msg_type == "createSurface":
            catalog_id = payload.get("catalogId")
            if catalog_id is not None and catalog_id not in ALLOWED_CATALOGS:
                raise A2UIValidationError(f"Unsupported catalogId: {catalog_id!r}")
            _scan_value_security(payload)
            bounced_payload = copy.deepcopy(payload)
            if isinstance(payload.get("components"), list):
                bounced_payload["components"] = _bounce_component_list(
                    payload["components"], user, schema_cache, path_doctypes
                )
            if "dataModel" in payload and payload["dataModel"] is not None:
                bounced_payload["dataModel"] = _bounce_data_model_value(
                    copy.deepcopy(payload["dataModel"]),
                    base_path="/",
                    path_doctypes=path_doctypes,
                    user=user,
                )
            bounced_messages.append({"version": A2UI_VERSION, "createSurface": bounced_payload})

        elif msg_type == "updateComponents":
            raw_components = payload.get("components")
            if not isinstance(raw_components, list):
                raise A2UIValidationError("updateComponents.components must be a list")

            kept_components = _bounce_component_list(
                raw_components, user, schema_cache, path_doctypes
            )
            bounced_messages.append(
                {
                    "version": A2UI_VERSION,
                    "updateComponents": {
                        "surfaceId": surface_id,
                        "components": kept_components,
                    },
                }
            )

        elif msg_type == "updateDataModel":
            path = payload.get("path", "/")
            _validate_path_pointer(path)
            bounced_val = _bounce_data_model_value(
                copy.deepcopy(payload.get("value")),
                base_path=path,
                path_doctypes=path_doctypes,
                user=user,
            )
            bounced_messages.append(
                {
                    "version": A2UI_VERSION,
                    "updateDataModel": {
                        "surfaceId": surface_id,
                        "path": path,
                        "value": bounced_val,
                    },
                }
            )

        elif msg_type == "deleteSurface":
            bounced_messages.append({"version": A2UI_VERSION, "deleteSurface": {"surfaceId": surface_id}})

    return bounced_messages


def build_surface_envelope(
    surface_id: str,
    components: list[dict[str, Any]],
    data_model: dict[str, Any],
    catalog_id: str = CATALOG_ERP_V1,
) -> list[dict[str, Any]]:
    """Build a canonical A2UI v1.0 createSurface + updateComponents + updateDataModel envelope."""
    if not isinstance(surface_id, str) or not surface_id.strip():
        raise A2UIValidationError("surface_id must be a non-empty string")
    if catalog_id not in ALLOWED_CATALOGS:
        raise A2UIValidationError(f"Unsupported catalog_id: {catalog_id!r}")

    return [
        {
            "version": A2UI_VERSION,
            "createSurface": {
                "surfaceId": surface_id,
                "catalogId": catalog_id,
            },
        },
        {
            "version": A2UI_VERSION,
            "updateComponents": {
                "surfaceId": surface_id,
                "components": copy.deepcopy(components),
            },
        },
        {
            "version": A2UI_VERSION,
            "updateDataModel": {
                "surfaceId": surface_id,
                "path": "/",
                "value": copy.deepcopy(data_model if data_model is not None else {}),
            },
        },
    ]
