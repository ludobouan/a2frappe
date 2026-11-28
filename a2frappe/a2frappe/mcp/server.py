"""JSON-RPC 2.0 MCP server core for A2Frappe."""

from __future__ import annotations

import copy
import inspect
import json
from typing import Any, Callable

from a2frappe import __version__ as APP_VERSION
from a2frappe.a2frappe.doctype.a2frappe_audit_log.a2frappe_audit_log import record_audit_log
from a2frappe.a2frappe.mcp.resources import ResourceNotFoundError, list_resources, read_resource

PROTOCOL_VERSION = "2025-03-26"

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
RESOURCE_NOT_FOUND = -32002

ToolProvider = Callable[[], list[dict[str, Any]]]


def _jsonrpc_result(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


def _is_valid_jsonrpc_id(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, bool):
        return False
    return isinstance(value, (str, int, float))


def load_registered_tools(tool_provider: ToolProvider | None = None) -> list[dict[str, Any]]:
    """Load tool definitions from workflows.registry or an injected provider."""
    if tool_provider is not None:
        return list(tool_provider())

    try:
        from a2frappe.a2frappe.workflows.registry import get_tools
    except ImportError:
        return []

    return list(get_tools())


def format_tool_definition(tool: dict[str, Any]) -> dict[str, Any]:
    """Convert an internal tool entry to MCP tools/list format, preserving exact _meta."""
    formatted: dict[str, Any] = {
        "name": tool["name"],
        "description": tool.get("description", ""),
        "inputSchema": copy.deepcopy(
            tool.get("inputSchema") or {"type": "object", "properties": {}}
        ),
    }
    if "title" in tool and tool["title"] is not None:
        formatted["title"] = tool["title"]

    raw_meta = tool["_meta"] if "_meta" in tool else tool.get("meta")
    if raw_meta is not None:
        formatted["_meta"] = copy.deepcopy(raw_meta)

    return formatted


def _invoke_tool_handler(handler: Callable[..., Any], arguments: dict[str, Any], user: str) -> Any:
    """Invoke a tool handler supporting both (args, user) and (args) signatures."""
    try:
        sig = inspect.signature(handler)
        params = [
            p
            for p in sig.parameters.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
        if has_varargs or len(params) >= 2:
            return handler(arguments, user)
        return handler(arguments)
    except (TypeError, ValueError):
        return handler(arguments, user)


def _normalize_tool_result(result: Any) -> dict[str, Any]:
    """Normalize handler return value into MCP CallToolResult shape."""
    if isinstance(result, dict) and "content" in result:
        return result
    if isinstance(result, dict):
        text = json.dumps(result, default=str)
        normalized: dict[str, Any] = {"content": [{"type": "text", "text": text}]}
        if "structuredContent" in result:
            normalized["structuredContent"] = result["structuredContent"]
        if "isError" in result:
            normalized["isError"] = bool(result["isError"])
        return normalized
    if isinstance(result, str):
        return {"content": [{"type": "text", "text": result}]}
    return {"content": [{"type": "text", "text": json.dumps(result, default=str)}]}


def _extract_audit_target(arguments: dict[str, Any], result: dict[str, Any]) -> tuple[str | None, str | None]:
    doctype_name = arguments.get("doctype") or arguments.get("doctype_name")
    docname = arguments.get("docname") or arguments.get("name")
    structured = result.get("structuredContent")
    if isinstance(structured, dict):
        doctype_name = doctype_name or structured.get("doctype")
        docname = docname or structured.get("docname")
    return (
        str(doctype_name) if doctype_name else None,
        str(docname) if docname else None,
    )


class McpServer:
    """Stateless JSON-RPC 2.0 dispatcher for MCP 2025-03-26 and SEP-1865."""

    def __init__(
        self,
        *,
        tool_provider: ToolProvider | None = None,
        resource_lister: Callable[[], list[dict[str, Any]]] | None = None,
        resource_reader: Callable[[str], dict[str, Any]] | None = None,
    ) -> None:
        self._tool_provider = tool_provider
        self._list_resources = resource_lister or list_resources
        self._read_resource = resource_reader or read_resource

    def handle_payload(self, payload: Any, *, user: str) -> dict[str, Any] | list[dict[str, Any]] | None:
        """Process a decoded JSON-RPC 2.0 single object or batch array."""
        if isinstance(payload, list):
            if not payload:
                return _jsonrpc_error(None, INVALID_REQUEST, "Invalid Request: empty batch")
            responses: list[dict[str, Any]] = []
            for item in payload:
                resp = self._handle_single(item, user=user)
                if resp is not None:
                    responses.append(resp)
            return responses if responses else None

        if isinstance(payload, dict):
            return self._handle_single(payload, user=user)

        return _jsonrpc_error(None, INVALID_REQUEST, "Invalid Request")

    def _handle_single(self, request: Any, *, user: str) -> dict[str, Any] | None:
        if not isinstance(request, dict):
            return _jsonrpc_error(None, INVALID_REQUEST, "Invalid Request")

        has_id = "id" in request
        req_id = request.get("id")
        if has_id and not _is_valid_jsonrpc_id(req_id):
            return _jsonrpc_error(None, INVALID_REQUEST, "Invalid Request: invalid id")

        if request.get("jsonrpc") != "2.0":
            return _jsonrpc_error(req_id if has_id else None, INVALID_REQUEST, "Invalid Request: jsonrpc must be '2.0'")

        method = request.get("method")
        if not isinstance(method, str) or not method:
            return _jsonrpc_error(req_id if has_id else None, INVALID_REQUEST, "Invalid Request: missing method")

        params = request.get("params")
        if params is not None and not isinstance(params, dict):
            if not has_id:
                return None
            return _jsonrpc_error(req_id, INVALID_PARAMS, "Invalid params: expected object")
        params_dict: dict[str, Any] = params or {}

        # Notifications without id must not emit a response object.
        if not has_id:
            if method == "notifications/initialized" or method.startswith("notifications/"):
                return None
            # Dispatch side effects only if valid method; suppress any error per JSON-RPC 2.0.
            try:
                self._dispatch_method(method, params_dict, user=user)
            except Exception:
                return None
            return None

        try:
            result = self._dispatch_method(method, params_dict, user=user)
            return _jsonrpc_result(req_id, result)
        except _RpcMethodError as exc:
            return _jsonrpc_error(req_id, exc.code, exc.message, exc.data)
        except Exception as exc:  # pragma: no cover - defensive guard
            return _jsonrpc_error(req_id, INTERNAL_ERROR, f"Internal error: {exc}")

    def _dispatch_method(self, method: str, params: dict[str, Any], *, user: str) -> dict[str, Any]:
        if method == "initialize":
            return {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                },
                "serverInfo": {
                    "name": "a2frappe",
                    "version": APP_VERSION,
                },
            }

        if method == "notifications/initialized":
            return {}

        if method == "ping":
            return {}

        if method == "tools/list":
            tools = load_registered_tools(self._tool_provider)
            return {"tools": [format_tool_definition(tool) for tool in tools]}

        if method == "tools/call":
            return self._handle_tools_call(params, user=user)

        if method == "resources/list":
            return {"resources": self._list_resources()}

        if method == "resources/read":
            uri = params.get("uri")
            if not isinstance(uri, str) or not uri.strip():
                raise _RpcMethodError(INVALID_PARAMS, "Invalid params: 'uri' is required")
            try:
                return self._read_resource(uri.strip())
            except ResourceNotFoundError as exc:
                raise _RpcMethodError(RESOURCE_NOT_FOUND, str(exc)) from exc

        raise _RpcMethodError(METHOD_NOT_FOUND, f"Method not found: {method}")

    def _handle_tools_call(self, params: dict[str, Any], *, user: str) -> dict[str, Any]:
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or not tool_name.strip():
            raise _RpcMethodError(INVALID_PARAMS, "Invalid params: 'name' is required")

        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        elif not isinstance(arguments, dict):
            raise _RpcMethodError(INVALID_PARAMS, "Invalid params: 'arguments' must be an object")

        tools = load_registered_tools(self._tool_provider)
        tool = next((t for t in tools if t.get("name") == tool_name), None)
        if tool is None:
            record_audit_log(
                user=user,
                tool_name=tool_name,
                status="error",
                details="Unknown tool requested",
            )
            raise _RpcMethodError(INVALID_PARAMS, f"Unknown tool: {tool_name}")

        handler = tool.get("handler")
        if not callable(handler):
            raise _RpcMethodError(INTERNAL_ERROR, f"Tool '{tool_name}' has no callable handler")

        try:
            raw_result = _invoke_tool_handler(handler, arguments, user)
            normalized = _normalize_tool_result(raw_result)
        except PermissionError as exc:
            record_audit_log(
                user=user,
                tool_name=tool_name,
                doctype_name=arguments.get("doctype"),
                docname=arguments.get("docname"),
                status="denied",
                details=str(exc),
            )
            return {
                "content": [{"type": "text", "text": f"Permission denied: {exc}"}],
                "isError": True,
            }
        except Exception as exc:
            record_audit_log(
                user=user,
                tool_name=tool_name,
                doctype_name=arguments.get("doctype"),
                docname=arguments.get("docname"),
                status="error",
                details=str(exc),
            )
            return {
                "content": [{"type": "text", "text": f"Tool execution error: {exc}"}],
                "isError": True,
            }

        doctype_name, docname = _extract_audit_target(arguments, normalized)
        status = "error" if normalized.get("isError") else "success"
        record_audit_log(
            user=user,
            tool_name=tool_name,
            doctype_name=doctype_name,
            docname=docname,
            status=status,
            details={"arguments_keys": sorted(arguments.keys())},
        )
        return normalized


class _RpcMethodError(Exception):
    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data
