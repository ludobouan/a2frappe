app_name = "a2frappe"
app_title = "A2Frappe"
app_publisher = "a2frappe contributors"
app_description = "Pure-Frappe Streamable HTTP MCP Apps & Hybrid A2UI 1.0 Engine"
app_email = "maintainers@a2frappe.org"
app_license = "MIT"

required_apps = ["frappe", "erpnext"]

# Pure-Frappe Streamable HTTP MCP Apps endpoint (/mcp)
page_renderer = ["a2frappe.a2frappe.mcp.transport.McpEndpointRenderer"]

# Whitelisted fallback endpoint: /api/method/a2frappe.a2frappe.mcp.transport.handle_rpc
