# a2frappe Implementation Plan & Test Strategy

This document defines the phased build plan, reproducible Frappe/ERPNext v16 Docker environment, and verification suite for coding and testing agents.

---

## 1. Verified Dependency & Platform Matrix

| Layer | Package / Image | Verified Spec / Version | Notes |
|---|---|---|---|
| Frappe / ERPNext | `frappe/erpnext` | `version-16` (`v16.x`, Python `>=3.14,<3.15`) | Build backend `flit_core >=3.4,<4`; `[tool.bench.frappe-dependencies] frappe = ">=16.0.0-dev,<17.0.0"` |
| MCP Apps SDK | `@modelcontextprotocol/ext-apps` | `^2.0.4` | `App`, `applyDocumentTheme`, `applyHostStyleVariables`, `app.callServerTool`, `app.getHostCapabilities` |
| A2UI Renderer | `@a2ui/lit`, `@a2ui/web_core`, `@a2ui/markdown-it` | `^0.15.0` | Implements A2UI v1.0 protocol (`MessageProcessor`, `basicCatalog` at `@a2ui/web_core/catalogs/basic/v1`, `<a2ui-surface>`). Verify exact event name (`a2uiaction` vs `a2ui-action`) & `version` const in installed `.d.ts` during Milestone 2 |
| UI Runtime | `lit`, `zod` | `lit ^3.2.0`, `zod ^3.24.0` | Node 20+ / Node 24 |
| Bundler & Tests | `vite`, `vite-plugin-singlefile`, `vitest` | `vite-plugin-singlefile ^2.3.4` | Dual output: single-file HTML (`< 10 MiB`, zero external URLs) + Desk ES module |

---

## 2. Phased Implementation Milestones

### Milestone 1: Frappe App Foundation, Settings & Bouncer
- Create `A2Frappe Settings` (Single DocType: `enabled`, `write_gate_ttl_seconds` default `600`, `allow_direct_draft_creation` default `0`, `audit_logging_enabled` default `1`) and `A2Frappe Audit Log` DocType.
- Implement `a2frappe/bouncer/`:
  - `schema_bouncer.py`: `frappe.has_permission()`, `meta.get_permitted_fieldnames()`, `meta.get_permlevel_access()`, Link-target permission filtering.
  - `a2ui_validator.py`: Strict validation of A2UI v1.0 messages (`createSurface`, `updateComponents`, `updateDataModel`, `deleteSurface`), component catalog allowlist, `@path` sanity checks, and URI sanitization.
- Implement `a2frappe/mcp/write_gate.py`:
  - `mint_token()`, `peek_token()`, and atomic `consume_token()` using Redis `GETDEL` (or Lua atomic delete) via `frappe.cache`.
  - Canonical SHA-256 payload hashing, user binding, TTL enforcement, and permission re-verification on commit.

### Milestone 2: Pure-Frappe Streamable HTTP MCP Endpoint
- Implement `a2frappe/mcp/transport.py`:
  - Custom `page_renderer` (route `/mcp`) returning `werkzeug.wrappers.Response` with raw JSON-RPC 2.0 (no `{"message": ...}` wrapper).
  - Verify OAuth 2.0 Bearer auth + `validate_csrf_token` interaction in Frappe v16 Docker container so Bearer clients can `POST /mcp` cleanly while browser cookie sessions remain CSRF-protected.
- Implement `a2frappe/mcp/server.py` & `registry.py`:
  - JSON-RPC methods: `initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call`, `resources/list`, `resources/read`.
  - Serve `ui://a2frappe/surface.html` with MIME `text/html;profile=mcp-app` from `a2frappe/public/mcp_app/surface.html` (with an optional dev-mode path override via site config `a2frappe_dev_surface_html` for rapid iteration).
  - Register core tools:
    - `a2f_open_workspace` (entrypoint `aux_pane` + `global`, all args optional)
    - `a2f_query_doctype` (read-only list/record query -> `ErpRecordList` / `ErpField` surface)
    - `a2f_render_surface` (LLM Composer tool -> validates & bounces arbitrary A2UI v1.0 component graph against user permissions)
    - `a2f_commit_action` (`visibility: ["app"]`)
    - `a2f_fetch_record_detail` (`visibility: ["app"]`)
    - `a2f_resolve_link` (`visibility: ["app"]`)

### Milestone 3: Frontend Espresso Catalog & Dual Vite Build
- Inspect installed `@a2ui/lit@0.15.0` and `@a2ui/web_core@0.15.0` type definitions in `frontend/node_modules/` to confirm exact `A2uiSurface` event names, custom catalog registration hooks, and v1.0 `version` constant.
- Implement Espresso theme tokens (`frontend/src/styles/espresso-tokens.css`) mapping `--color-*` and `--font-sans` host style variables with light/dark fallbacks.
- Implement the 12 `@a2ui/lit` custom Espresso blocks in `frontend/src/components/`:
  `ErpField`, `ErpChildTable`, `ErpRecordList`, `ErpMatchRow`, `ErpActionBar`, `ErpDiffView`, `ErpKpiCard`, `ErpStatusBanner`, `ErpChart`, `ErpKanban`, `ErpTimeline`, `ErpPrintPreview`.
- Implement `frontend/src/mcp-app.ts`:
  - Instantiate `new App({ name: "a2frappe", version: "0.1.0" }, {})`.
  - Register `ontoolinput`, `ontoolresult`, `ontoolcancelled`, `onhostcontextchanged` **before** `await app.connect()`.
  - Apply `applyDocumentTheme` and `applyHostStyleVariables`, wire `ErpActionBar` / `ErpField` actions to `app.callServerTool(...)`, and gate `sendMessage` / `updateModelContext` features on `app.getHostCapabilities()`.
- Configure dual Vite configs (`vite.mcp.config.ts` -> `a2frappe/public/mcp_app/surface.html` via `vite-plugin-singlefile`; `vite.desk.config.ts` -> `a2frappe/public/dist/`).
- Enforce build check: output `surface.html` `< 10 MiB` and zero external `http://` / `https://` script/stylesheet references.

### Milestone 4: Flagship v1 Workflows
- **Workflow 1 — AI Document Inbox (`a2frappe/workflows/document_inbox.py`):**
  - `a2f_inbox_analyze_invoice`: Accepts uploaded/extracted invoice payload (or File docname), fuzzy-matches `Supplier`, `Item`, and open `Purchase Order`s via Frappe ORM, detects duplicate `bill_no`, mints `Purchase Invoice` write-gate token, emits Reconciliation Card (`ErpStatusBanner`, `ErpMatchRow`, `ErpDiffView`, `ErpKpiCard`, `ErpActionBar`).
- **Workflow 2 — Manufacturing Completion & BOM Backflush (`a2frappe/workflows/mfg_backflush.py`):**
  - `a2f_mfg_prepare_completion`: Resolves `Work Order` + `BOM` + `Bin` stock balances, computes backflush/scrap lines, checks shortages, mints `Stock Entry` (`Manufacture`) write-gate token, emits Backflush & Stock Check Card (`ErpKpiCard`, `ErpStatusBanner`, `ErpChildTable`, `ErpActionBar`).

### Milestone 5: Frappe Desk Integration & Packaging
- Embed the reusable ES module bundle into a Frappe Desk Page (`a2frappe-workspace`) so ERPNext users can invoke and test surfaces directly inside Desk as well as from Antigravity / external MCP hosts.
- Add example Antigravity plugin/MCP configuration docs for connecting via Streamable HTTP + OAuth 2.0 Bearer.

---

## 3. Reproducible Docker Compose ERPNext v16 Dev/Test Plan

All integration tests run against an isolated, reproducible ERPNext v16 stack in `docker/` using official `frappe/erpnext:version-16` images:

1. **Services (`docker/compose.yaml`):**
   - `db`: `mariadb:10.11` (configured with Frappe's UTF8MB4 / Barracuda flags)
   - `redis-cache` & `redis-queue`: `redis:7-alpine`
   - `configurator`: One-shot container writing `common_site_config.json`
   - `create-site`: One-shot container creating site `a2f.localhost`, installing `erpnext` and `a2frappe` (with `--force` / idempotent check), and seeding minimal test fixtures (Supplier, Items, Warehouse, BOM, Work Order, Purchase Order, restricted-role User, OAuth Client).
   - `backend`: `frappe/erpnext:version-16` with repo root bind-mounted at `/home/frappe/frappe-bench/apps/a2frappe` and installed editable via `/home/frappe/frappe-bench/env/bin/pip install --no-deps -e /home/frappe/frappe-bench/apps/a2frappe`.
   - `frontend`: Nginx (`frappe/erpnext:version-16`) exposing port `8080` -> `backend:8000` for HTTP/MCP requests.
2. **One-Command Developer Boot:**
   ```bash
   docker compose -f docker/compose.yaml up -d
   ```

---

## 4. Verification & E2E Test Plan for Agents

| Test Layer | Runner | Scope & Pass Criteria |
|---|---|---|
| Frontend Unit & Schema Tests | `cd frontend && npm test` (Vitest) | All 12 Espresso components render & emit valid `userAction`; `MessageProcessor` processes valid A2UI v1.0 envelopes; `zod` schemas reject invalid actions; `surface.html` build size `< 10 MiB` and CSP scan finds 0 external `src`/`href` URLs. |
| Python Unit Tests | `bench --site a2f.localhost run-tests --app a2frappe` | Write-gate token mint/TTL/single-use atomic consumption; cross-user token rejection; Bouncer `permlevel` & `has_permission` stripping; A2UI v1.0 validator; Document Inbox matching logic; Manufacturing BOM backflush math. |
| Live Streamable HTTP MCP Protocol Tests | `pytest tests/integration/` against `http://localhost:8080/mcp` | Unauthenticated `POST /mcp` -> `401`; OAuth Bearer `POST /mcp` `initialize` + `tools/list` + `resources/read` (`text/html;profile=mcp-app`, raw JSON-RPC with zero `{"message":...}` wrapper, no CSRF 400 error); `visibility: ["app"]` tools rejected if called as model without app context or validated properly; `a2f_open_workspace` works with `{}`. |
| Permission & Write-Gate E2E | `pytest tests/integration/test_workflows_e2e.py` | Restricted user cannot read forbidden DocType/fields via Bouncer; Document Inbox prepares Reconciliation Card and `a2f_commit_action` creates Draft `Purchase Invoice` once (second replay fails); Manufacturing flow creates Draft `Stock Entry` (`Manufacture`) with adjusted quantities. |
