# a2frappe

**Pure-Frappe Streamable HTTP MCP Apps & Hybrid A2UI 1.0 Engine for Frappe / ERPNext v16+**

`a2frappe` brings interactive, permission-enforced agentic user interfaces directly into Frappe and ERPNext without external Node sidecars or core patches. Any MCP Apps–compatible AI host (such as Antigravity, Claude Desktop, or custom A2UI clients) connects straight to your Frappe site over Streamable HTTP and renders live, schema-validated ERPNext components inside sandboxed MCP App iframes or inside Frappe Desk itself.

---

## Core Architecture

1. **Pure-Frappe Streamable HTTP MCP Apps Endpoint**
   - Exposes JSON-RPC 2.0 Streamable HTTP directly from Frappe (zero core patches, Frappe Cloud compatible).
   - Serves the self-contained MCP App HTML resource at `ui://a2frappe/surface.html` (`text/html;profile=mcp-app`, `< 10 MiB`, strict CSP with zero external CDN dependencies).
   - Authenticates via Frappe OAuth 2.0 Bearer tokens or Frappe Desk session cookies (`allow_guest=False`).
   - Supports SEP-1865 `_meta.ui.resourceUri`, app-only tools (`visibility: ["app"]`), and Antigravity side-pane / sidebar entrypoints (`com.google.antigravity/ui`).

2. **Hybrid A2UI 1.0 Engine ("Smart ERP Lego Blocks + LLM Composer + Bouncer")**
   - **Smart ERP Lego Blocks**: 12 Frappe Espresso–styled `@a2ui/lit` custom components (`ErpField`, `ErpChildTable`, `ErpRecordList`, `ErpMatchRow`, `ErpActionBar`, `ErpDiffView`, `ErpKpiCard`, `ErpStatusBanner`, `ErpChart`, `ErpKanban`, `ErpTimeline`, `ErpPrintPreview`) built into both a single-file MCP App bundle and a reusable ES module bundle for Frappe Desk.
   - **LLM Composer**: Agents emit declarative A2UI v1.0 JSONL/JSON surfaces (`createSurface`, `updateComponents`, `updateDataModel`) over standard MCP tool results (`structuredContent`).
   - **Schema & Permission Bouncer**: Every surface and data-model payload passes through a server-side Frappe Bouncer that checks `frappe.has_permission()`, `frappe.get_meta()`, `permlevel` field visibility, and link targets—stripping unauthorized fields or rejecting unauthorized DocTypes before anything reaches the UI.

3. **Strict Write-Gating Token Flow**
   - Read-only queries and interactive UI previews never mutate the database.
   - Committing a record requires explicit user confirmation in the UI (`ErpActionBar` -> `app.callServerTool("a2f_commit_action", ...)`), presenting a single-use, user-bound, TTL-bound commit token stored in Frappe's Redis cache.
   - On commit, the server atomically consumes the token, re-verifies all `frappe.has_permission()` checks, and creates/updates the document (`Draft` by default, configurable via `A2Frappe Settings`).

---

## Flagship v1 Workflows

- **AI Document Inbox**: Drop a vendor PDF/invoice -> fuzzy-match Supplier, Items, and Purchase Orders in an interactive `ErpMatchRow` + `ErpDiffView` Reconciliation Card -> user confirms -> write-gated Draft Purchase Invoice.
- **Manufacturing Completion & BOM Backflush**: Describe production completion in natural language -> inspect Work Order, BOM explosion, and bin stock availability in an interactive Backflush & Stock Check Card -> adjust actual consumed quantities -> write-gated Manufacture `Stock Entry`.

---

## Documentation

- [Architecture Specification](docs/ARCHITECTURE.md)
- [Implementation Plan & Testing Strategy](docs/IMPLEMENTATION_PLAN.md)

---

## Repository Layout

```text
a2frappe/
├── pyproject.toml           # Frappe v16 app packaging (flit_core)
├── a2frappe/                # Frappe Python application
│   ├── hooks.py
│   ├── modules.txt
│   └── a2frappe/            # Module directory (DocTypes, MCP, Bouncer, Workflows)
├── frontend/                # Lit + @a2ui/lit + @modelcontextprotocol/ext-apps + Vite + Vitest
├── docker/                  # Reproducible ERPNext v16 Docker Compose dev/test environment
└── docs/                    # Architecture & implementation plan
```

---

## License

[MIT](LICENSE)
