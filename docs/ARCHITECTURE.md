# a2frappe Architecture Specification

**Status:** Draft v0.1 (Pre-Implementation Architecture)  
**Target Platform:** Frappe Framework v16+ & ERPNext v16+ (Python 3.14, Node 20+/24)  
**Protocol Targets:** MCP (2025-03-26 / Streamable HTTP), MCP Apps (SEP-1865 / `@modelcontextprotocol/ext-apps` v2.0.4), A2UI v1.0 (`@a2ui/lit` / `@a2ui/web_core` v0.15.0)

---

## 1. Architectural Vision

`a2frappe` turns any Frappe / ERPNext v16 site into a native, zero-sidecar **MCP Apps & A2UI 1.0 server**. Instead of running an external Node.js or Python proxy with privileged API keys, `a2frappe` runs **inside Frappe's own request lifecycle**:

- **Zero Core Patches / Frappe Cloud Compatible:** Uses standard Frappe `hooks.py` (`page_renderer` / `website_route_rules` / `@frappe.whitelist`), standard Frappe DocTypes, Redis cache, and Frappe OAuth 2.0.
- **Hybrid A2UI 1.0 Engine ("Smart ERP Lego Blocks + LLM Composer + Schema/Permission Bouncer"):** Agents never emit raw HTML or unverified SQL. They compose declarative A2UI v1.0 surfaces from a curated 12-component **Frappe Espresso** catalog (`@a2ui/lit`), and every surface + data model passes through a deterministic server-side **Frappe Bouncer** before rendering.
- **Strict Write-Gating:** Read/query tools and UI rendering are strictly non-mutating. Database writes occur only when the human user explicitly confirms an action in the rendered MCP App UI, redeeming a single-use, user-bound, TTL-bound commit token.

```text
+-----------------------------------------------------------------------+
| Host (Antigravity / MCP Apps Host / Frappe Desk Embedded Surface)     |
|                                                                       |
|  +-----------------------+       postMessage (JSON-RPC / SEP-1865)    |
|  | Host Conversation /   | <=======================================+  |
|  | Model & Tool Runtime  |                                         |  |
|  +-----------+-----------+       +-------------------------------+ |  |
|              |                   | Sandboxed iframe (ui://...)   | |  |
|              | Streamable HTTP   | - @modelcontextprotocol/      | |  |
|              | POST /mcp         |   ext-apps (App v2.0.4)       | |  |
|              | (Bearer / Cookie) | - @a2ui/web_core v0.15.0      | |  |
|              v                   | - @a2ui/lit v0.15.0           | |  |
|  +-----------+-------------------+ - 12 Frappe Espresso Blocks   | |  |
|  |                               +-------------------------------+ |  |
+--+-----------------------------------------------------------------+--+
   |
   v  (HTTPS / Streamable HTTP JSON-RPC 2.0)
+-----------------------------------------------------------------------+
| Frappe v16 Site (a2frappe App — Zero Core Patches)                    |
|                                                                       |
|  1. Transport & Auth Layer (/api/method/a2frappe... + /mcp route)     |
|     - Raw werkzeug.wrappers.Response (no {"message": ...} wrapper)    |
|     - OAuth 2.0 Bearer (stateless) or Desk Session + CSRF             |
|                                                                       |
|  2. MCP Server Core (JSON-RPC 2.0 Dispatch)                           |
|     - initialize, tools/list, tools/call, resources/list,             |
|       resources/read (ui://a2frappe/surface.html)                     |
|                                                                       |
|  3. Hybrid A2UI 1.0 Engine & Schema/Permission Bouncer                |
|     - Catalog & Component Validator (A2UI v1.0 envelope)              |
|     - frappe.has_permission() + frappe.get_meta() + permlevel filter  |
|     - DataModel sanitizer & link resolver                             |
|                                                                       |
|  4. Strict Write-Gating Store (Frappe Redis Cache)                    |
|     - Mint single-use commit token (user, session/client, TTL, hash)  |
|     - Atomic consume + permission re-check on a2f_commit_action       |
|                                                                       |
|  5. Domain Workflows & Tools                                          |
|     - Core ERP tools + Document Inbox + Manufacturing Backflush       |
+-----------------------------------------------------------------------+
```

---

## 2. Pure-Frappe Streamable HTTP MCP Apps Endpoint

### 2.1 HTTP Routing & Raw JSON-RPC Responses

Frappe's default `@frappe.whitelist()` JSON serializer wraps return values in `{"message": ...}`, which breaks JSON-RPC 2.0 (`{"jsonrpc": "2.0", "id": ..., "result": ...}`).

To serve compliant JSON-RPC 2.0 without patching Frappe core:

1. **Clean Endpoint Route (`/mcp`):** Register a custom `page_renderer` (or `website_route_rules`) in `a2frappe/hooks.py` pointing `/mcp` to `a2frappe.mcp.transport.McpEndpointRenderer`, alongside a whitelisted fallback method (`/api/method/a2frappe.mcp.transport.handle_rpc`) if required by reverse proxies.
2. **Raw Werkzeug Response:** The handler returns an explicit `werkzeug.wrappers.Response(response=json.dumps(payload), status=status_code, content_type="application/json")` (or `text/event-stream` when streaming SSE notifications is negotiated via `Accept: text/event-stream`). Because Frappe respects returned `Response` objects directly, no `{"message": ...}` envelope is added.
3. **Streamable HTTP Verbs:**
   - `POST /mcp`: Accepts single JSON-RPC 2.0 request objects or batch arrays (`initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call`, `resources/list`, `resources/read`). Sets/validates `Mcp-Session-Id` header when stateful MCP session tracking is enabled.
   - `GET /mcp`: Optional SSE stream (`405 Method Not Allowed` if host does not request streamable server-initiated push in v1, or lightweight SSE keepalive keyed by `Mcp-Session-Id`).
   - `DELETE /mcp`: Terminates the MCP session in Redis cache.

### 2.2 Authentication & CSRF Isolation

- **Guest Access Disabled:** Every MCP endpoint enforces authenticated user context (`frappe.session.user != "Guest"`), returning HTTP `401 Unauthorized` with `WWW-Authenticate: Bearer` when unauthenticated.
- **OAuth 2.0 Bearer (Primary for External AI Hosts):** Uses Frappe's built-in OAuth 2.0 provider (`OAuth Client`, `OAuth Bearer Token` in `frappe/auth.py` `validate_auth`). Every query and mutation runs strictly as `frappe.session.user`—never escalated to `Administrator`.
- **Desk Session Auth (Primary for Embedded Frappe Desk Surfaces):** Standard Frappe session cookie + `X-Frappe-CSRF-Token`.
- **CSRF Handling for `POST /mcp`:** In Frappe v16, `validate_csrf_token` runs on `POST` requests if a browser session cookie is present alongside a request without `X-Frappe-CSRF-Token`. For pure OAuth Bearer requests (where `Authorization: Bearer ...` is present and no Desk session cookie is relied upon), `a2frappe` must ensure clean stateless Bearer execution (verified in the v16 Docker integration suite; if Frappe's `before_request` or `auth.py` flags cookies, `McpEndpointRenderer` / `ignore_csrf` handling is isolated strictly to Bearer-authenticated `/mcp` requests without disabling CSRF for browser cookie sessions).

### 2.3 MCP Apps (SEP-1865) & Antigravity Extensions

`a2frappe` implements SEP-1865 (`@modelcontextprotocol/ext-apps` v2.0.4) plus Antigravity host extensions:

1. **UI Resource Declaration:**
   - URI: `ui://a2frappe/surface.html`
   - MIME type: `text/html;profile=mcp-app`
   - Size limit: Strictly `< 10 MiB` (target `< 500 KiB` gzipped / `< 1.5 MiB` uncompressed single-file HTML).
   - Resource `_meta.ui`:
     ```json
     {
       "ui": {
         "prefersBorder": false,
         "csp": {
           "connectDomains": [],
           "resourceDomains": [],
           "frameDomains": [],
           "baseUriDomains": []
         }
       }
     }
     ```
   - Zero external CDN links: default CSP `default-src 'none'` works out of the box because all scripts, styles, Lit runtime, `@a2ui/lit`, `@modelcontextprotocol/ext-apps`, and Frappe Espresso tokens are inlined into the single-file bundle.

2. **Tool Metadata & Visibility Rules:**
   - **UI-rendering model tools:** Include `_meta.ui.resourceUri = "ui://a2frappe/surface.html"`.
   - **App-only tools (hidden from LLM):** Include `_meta.ui.visibility = ["app"]`. Examples:
     - `a2f_commit_action`: Redeems a write-gate token and executes the confirmed Frappe write.
     - `a2f_fetch_record_detail`: Fetches payloads exceeding the 1 MiB trajectory cap or loads lazy child-table pages from the iframe via `app.callServerTool()`.
     - `a2f_resolve_link`: Live Link-field typeahead search from `ErpField` inside the iframe.
   - **Antigravity Entrypoints (`com.google.antigravity/ui`):**
     A flagship launcher tool `a2f_open_workspace` declares all arguments optional (so entrypoint `{}` invocation returns a sensible default workspace surface with KPIs, inbox queue, and quick workflows) and sets:
     ```json
     {
       "ui": { "resourceUri": "ui://a2frappe/surface.html" },
       "com.google.antigravity/ui": {
         "entrypoints": [
           { "type": "aux_pane", "title": "ERPNext Workspace" },
           { "type": "global", "title": "ERPNext" }
         ]
       }
     }
     ```
   - **Tool Result Shape & 1 MiB Trajectory Cap:**
     Every UI tool returns both:
     - `content`: Concise plain-text/markdown summary for the LLM context (no raw secrets or write-gate tokens exposed needlessly, though write-gate execution is also user-bound and requires UI interaction).
     - `structuredContent`: Validated A2UI v1.0 message array (`createSurface`, `updateComponents`, `updateDataModel`) + surface metadata. If a dataset exceeds ~750 KiB (below the 1 MiB trajectory cap), the tool returns a truncated summary plus a cursor/reference that the iframe hydrates via `app.callServerTool("a2f_fetch_record_detail", ...)`.

---

## 3. Hybrid A2UI 1.0 Engine

### 3.1 Why Hybrid ("Smart ERP Lego Blocks + LLM Composer + Bouncer")

Pure generic UIs (`Text`, `Button`, `TextField`) force LLMs to reinvent ERP grids, Link autocomplete, DocType status badges, child tables, and reconciliation diffs on every turn. Conversely, hardcoded static screens lose conversational flexibility.

`a2frappe` combines three layers:

1. **Smart ERP Lego Blocks (`@a2ui/lit` v0.15.0 + `@a2ui/web_core` v0.15.0):**
   - Custom catalog ID: `https://a2frappe.org/catalogs/erpnext/v1/catalog.json`
   - Built on `@a2ui/web_core` `MessageProcessor` + `@a2ui/lit` `<a2ui-surface>`, registered alongside `basicCatalog` (`https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json`).
   - Supports A2UI v1.0 messages (`createSurface`, `updateComponents`, `updateDataModel`, `deleteSurface`), flat adjacency-list component trees, `@path` data bindings, `@call` validators/formatters, and `userAction` dispatches.
2. **LLM Composer & Deterministic Surface Builders:**
   - Server tools can compose surfaces deterministically (for high-reliability flagship workflows like Document Inbox and BOM Backflush) **or** accept LLM-authored A2UI v1.0 component graphs via a validated composer tool (`a2f_render_surface`), where the Bouncer validates every node before emitting `structuredContent`.
3. **Frappe Schema & Permission Bouncer (`a2frappe/bouncer/`):**
   - Sits between any data source / LLM surface proposal and the MCP `structuredContent` output.

### 3.2 Schema & Permission Bouncer Guarantees

Before any A2UI surface leaves Frappe:

1. **DocType Access Gate:** Calls `frappe.has_permission(doctype, ptype="read", user=user)` (or `doc=doc` when a specific document is bound). Unauthorized DocTypes cause the entire component subtree or surface to be rejected with an explicit permission diagnostic.
2. **Field & `permlevel` Pruning:** Uses `meta = frappe.get_meta(doctype)` and `meta.get_permitted_fieldnames(permission_type="read", user=user)` (plus `get_permlevel_access`) to strip any field in `updateDataModel` or `ErpField`/`ErpChildTable`/`ErpRecordList` bindings that the user cannot read.
3. **Write Capability Annotation:** Checks `frappe.has_permission(doctype, ptype="write" | "create" | "submit", user=user)` and `permlevel` write permissions so `ErpField` / `ErpActionBar` automatically render read-only or hide disallowed commit actions.
4. **Component Catalog Allowlist:** Rejects unknown component types, unallowlisted URLs (XSS/javascript: URIs), and malformed `@path` pointers.
5. **Audit Trail:** Logs surface generation and permission denials to `A2Frappe Audit Log` (or structured Frappe error/audit logger) without leaking unauthorized field values.

---

## 4. Frappe Espresso `@a2ui/lit` 12-Component Catalog

All 12 custom components share **Frappe Espresso** visual tokens (clean 1px borders, subtle surface elevations, semantic status pills, tabular numeric alignment) mapped dynamically onto Antigravity host CSS variables (`--color-background-*`, `--color-text-*`, `--color-border-*`, `--color-ring-*`, `--font-sans`) via `applyHostStyleVariables()` and `applyDocumentTheme()` with safe Espresso light/dark fallbacks.

| # | Component | Purpose | Key Props / Bindings |
|---|---|---|---|
| 1 | `ErpField` | Schema-aware Frappe field (`Data`, `Link`, `Currency`, `Date`, `Select`, `Check`, `Float`, `Int`) | `doctype`, `fieldname`, `fieldtype`, `label`, `value` (`@path`), `options`, `readOnly`, `required` |
| 2 | `ErpChildTable` | Editable/read-only Frappe child table grid with row add/remove & numeric totals | `parentDoctype`, `childDoctype`, `fieldname`, `columns[]`, `rows` (`@path`), `readOnly` |
| 3 | `ErpRecordList` | Filterable/sortable ERP list view with status pills & row-click `userAction` | `doctype`, `columns[]`, `rows` (`@path`), `onSelectAction`, `emptyText` |
| 4 | `ErpMatchRow` | Side-by-side extracted vs. ERP master entity matcher with confidence score & override Link picker | `sourceLabel`, `sourceValue`, `matchedDoctype`, `matchedValue` (`@path`), `confidence`, `candidates[]` |
| 5 | `ErpActionBar` | Sticky confirmation bar bound to write-gate token & risk summary | `actions[]` (`label`, `variant`, `actionName`, `requiresConfirm`), `writeGateToken`, `summaryText` |
| 6 | `ErpDiffView` | Before/after field & line-item diff viewer for proposed ERP updates | `title`, `diffs` (`@path`: `[{ field, before, after, severity }]`) |
| 7 | `ErpKpiCard` | Tabular KPI metric card with delta badge & optional sparkline | `label`, `value` (`@path`), `currency`/`unit`, `delta`, `trend` (`up`/`down`/`flat`) |
| 8 | `ErpStatusBanner` | DocStatus / validation / stock-shortage alert banner | `severity` (`info`/`success`/`warning`/`danger`), `title`, `message`, `details[]` |
| 9 | `ErpChart` | Lightweight SVG/Canvas chart (bar, line, donut) with zero external CDN dependencies | `chartType`, `title`, `series` (`@path`), `labels` (`@path`) |
| 10 | `ErpKanban` | Stage-grouped cards (e.g., Work Orders, Purchase Orders, Issues) | `doctype`, `groupField`, `columns[]`, `cards` (`@path`), `onCardAction` |
| 11 | `ErpTimeline` | Chronological document activity, approvals, and workflow transitions | `events` (`@path`: `[{ timestamp, actor, title, detail, tone }]`) |
| 12 | `ErpPrintPreview` | Clean structured preview of an ERP voucher / invoice / Stock Entry before commit | `doctype`, `docname`, `header` (`@path`), `lines` (`@path`), `totals` (`@path`) |

### 4.1 Dual Vite Build Pipeline

`frontend/` produces two distinct artifacts from the same TypeScript/Lit source tree:

1. **MCP App Single-File Bundle (`a2frappe/public/mcp_app/surface.html`):**
   - Built with Vite + `vite-plugin-singlefile` (`v2.3.4`).
   - Bundles `@modelcontextprotocol/ext-apps`, `@a2ui/web_core`, `@a2ui/lit`, `@a2ui/markdown-it`, `lit`, and all 12 Espresso blocks into one inline HTML file (`< 10 MiB`, zero external `<script>`/`<link>`/`@import` URLs).
   - Served by `resources/read` for `ui://a2frappe/surface.html`.
2. **Frappe Desk ES Module Bundle (`a2frappe/public/dist/a2frappe-ui.es.js`):**
   - Standard Vite library build exporting `<a2f-surface-host>` and the 12 Espresso Lit components for direct embedding inside Frappe Desk Pages, Workspaces, or Form sidebars without iframe overhead.

---

## 5. Strict Write-Gating Token Flow

LLMs can propose writes, **never** commit them silently.

### 5.1 Lifecycle

1. **Prepare / Preview (Non-Mutating):**
   - A workflow tool (e.g., `a2f_prepare_purchase_invoice` or `a2f_prepare_stock_entry`) validates inputs via the Bouncer, computes the exact target `doctype`, `action` (`create` / `update` / `submit`), and normalized document payload, and generates a cryptographically random `token = secrets.token_urlsafe(32)`.
   - The server stores a `WriteGatePayload` in Frappe Redis (`frappe.cache.set_value(f"a2f:wg:{token}", payload, expires_in_sec=ttl)`) containing:
     - `user`: `frappe.session.user`
     - `doctype`, `docname` (optional), `operation` (`create_draft`, `create_submitted`, `update`)
     - `payload_hash`: SHA-256 of canonicalized JSON payload
     - `doc_payload`: canonicalized dict
     - `created_at`, `expires_at` (default TTL: 600s, configurable in `A2Frappe Settings`)
   - The tool returns an A2UI surface featuring `ErpDiffView` / `ErpMatchRow` / `ErpPrintPreview` and an `ErpActionBar` holding `writeGateToken`.
2. **User Edits & Re-Binding in UI:**
   - If the user overrides a matched Supplier, Item, Warehouse, or Quantity in the UI (`ErpMatchRow`, `ErpField`, `ErpChildTable`), those edits are held in the A2UI data model and passed alongside `token` when clicking Confirm (validated on commit against allowed editable fields; structural mutations re-issue or re-validate the proposal).
3. **Explicit Commit (`a2f_commit_action`, `visibility: ["app"]`):**
   - Triggered **only** by the user clicking the confirm button in `ErpActionBar`, which invokes `app.callServerTool({ name: "a2f_commit_action", arguments: { token, overrides } })`.
   - Because `a2f_commit_action` has `visibility: ["app"]`, the LLM never sees it in `tools/list` and cannot invoke it autonomously.
   - Server commit sequence:
     1. Atomically fetch & delete `a2f:wg:{token}` in Redis (using Redis Lua script or `getdel` semantics via `frappe.cache` to prevent race-condition double commits).
     2. Verify token exists and has not expired.
     3. Verify `stored.user == frappe.session.user` (prevents cross-user token replay).
     4. Re-check `frappe.has_permission(doctype, ptype=..., user=frappe.session.user)` and field `permlevel` write access for any user overrides.
     5. Execute `doc = frappe.get_doc(...)` -> `doc.insert()` (as Draft by default; `doc.submit()` only if the gated operation explicitly requested submit and user has `submit` permission).
     6. Return updated A2UI surface showing `ErpStatusBanner` (success + created `docname`) and updated `ErpPrintPreview` / Desk link.
4. **Optional `A2Frappe Settings` Direct-Draft Toggle:**
   - An administrator may optionally enable `allow_direct_draft_creation` (scoped per-role or global in `A2Frappe Settings`, disabled by default) for headless/batch automation where Draft creation (never `submit`) is permitted without interactive confirmation, still strictly enforcing `frappe.has_permission(..., "create")`.

---

## 6. Flagship v1 Workflows

### 6.1 Workflow 1: AI Document Inbox (Invoice -> Draft Purchase Invoice)

- **Trigger:** User attaches/uploads or pastes vendor invoice content (PDF/text/extracted structured lines) in chat or opens the Document Inbox entrypoint.
- **Pipeline:**
  1. `a2f_inbox_analyze_invoice` extracts/normalizes vendor details, invoice number/date, currency, and line items, and queries ERPNext (`Supplier`, `Item`, `Purchase Order`, `Purchase Receipt`) using `frappe.get_list` (respecting user permissions).
  2. Computes confidence scores for Supplier match, Item code matches, tax/rate variances, and open PO line matches.
  3. Mints a write-gate token for `Purchase Invoice` (`create_draft`).
  4. Emits an A2UI **Reconciliation Card** surface using:
     - `ErpStatusBanner` (duplicate bill check via `bill_no` + `supplier`, variance warnings)
     - `ErpMatchRow` (Supplier & each line item with candidate dropdown/Link picker)
     - `ErpDiffView` (PO rate/qty vs. invoice rate/qty)
     - `ErpPrintPreview` / summary totals (`ErpKpiCard`)
     - `ErpActionBar` ("Create Draft Purchase Invoice" -> `a2f_commit_action`)
- **Commit Result:** Creates Draft `Purchase Invoice` linked to matched `Purchase Order` items, returning the created docname and link.

### 6.2 Workflow 2: Manufacturing Completion & BOM Backflush

- **Trigger:** Shop-floor supervisor or planner describes production completion in natural language (e.g., *"Completed 45 units of FG-Widget-A on WO-2026-0012, scrapped 2 units of raw aluminum"*).
- **Pipeline:**
  1. `a2f_mfg_prepare_completion` resolves `Work Order` (and its `BOM`, `fg_warehouse`, `wip_warehouse`, `source_warehouse`), verifies `Work Order` status (`In Process` / `Not Started`), and checks `Stock Entry` create permission.
  2. Explodes BOM required vs. transferred vs. consumed quantities and checks live `Bin` (`actual_qty`, `reserved_qty`) per warehouse.
  3. Mints a write-gate token for `Stock Entry` (`stock_entry_type = "Manufacture"`, `work_order = ...`, `fg_completed_qty = ...`).
  4. Emits an A2UI **Backflush & Stock Check Card** surface using:
     - `ErpKpiCard` row (Planned Qty, Completed Qty, Yield %, Pending Qty)
     - `ErpStatusBanner` (highlights any raw material shortage in `wip_warehouse` / `source_warehouse`)
     - `ErpChildTable` (editable actual consumed raw material quantities + scrap/over-consumption variance)
     - `ErpActionBar` ("Create Manufacture Stock Entry" -> `a2f_commit_action`; Draft by default, optional Submit if permitted and configured)
- **Commit Result:** Creates `Stock Entry` (`Manufacture`) with accurate `items` (`s_warehouse`, `t_warehouse`, `qty`, `basic_rate`, `is_finished_item`, `is_scrap_item`).
