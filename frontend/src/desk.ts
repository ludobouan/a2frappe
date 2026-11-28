import './styles/espresso-tokens.css';
export * from './styles/espresso-lit-styles.js';
export * from './catalog/erp-bridge.js';
export * from './catalog/erpnext-catalog.js';
export * from './components/index.js';
export { A2fSurfaceHost, type SurfaceHostActionEventDetail } from './surface-host.js';

import type {
  CommitActionResult,
  ErpBridge,
  HostCapabilitiesSummary,
  LinkOption,
} from './catalog/erp-bridge.js';
import { registerErpNextComponents } from './catalog/erpnext-catalog.js';
import './surface-host.js';

export interface FrappeDeskBridgeOptions {
  rpcEndpoint?: string;
  getCsrfToken?: () => string;
}

/**
 * Creates an ErpBridge for embedding <a2f-surface-host> directly inside Frappe Desk
 * Pages or Form sidebars using the authenticated Desk session + CSRF token.
 */
export function createFrappeDeskBridge(options?: FrappeDeskBridgeOptions): ErpBridge {
  const endpoint = options?.rpcEndpoint ?? '/mcp';
  const getCsrf =
    options?.getCsrfToken ??
    (() => (globalThis as { frappe?: { csrf_token?: string } }).frappe?.csrf_token ?? '');

  async function callMcpTool(name: string, args: Record<string, unknown>) {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
    };
    const csrf = getCsrf();
    if (csrf) {
      headers['X-Frappe-CSRF-Token'] = csrf;
    }
    const resp = await fetch(endpoint, {
      method: 'POST',
      credentials: 'same-origin',
      headers,
      body: JSON.stringify({
        jsonrpc: '2.0',
        id: Date.now(),
        method: 'tools/call',
        params: { name, arguments: args },
      }),
    });
    const payload = (await resp.json()) as {
      result?: {
        isError?: boolean;
        content?: Array<{ type: string; text?: string }>;
        structuredContent?: Record<string, unknown>;
      };
      error?: { message?: string };
    };
    if (payload.error) {
      throw new Error(payload.error.message || 'MCP RPC error');
    }
    return payload.result ?? {};
  }

  return {
    getCapabilities(): HostCapabilitiesSummary {
      return {
        serverTools: true,
        message: false,
        updateModelContext: false,
        openLinks: true,
      };
    },

    async resolveLink({ doctype, txt = '', filters, limit = 15 }): Promise<LinkOption[]> {
      const res = await callMcpTool('a2f_resolve_link', { doctype, txt, filters, limit });
      const opts = (res.structuredContent?.options ?? []) as Array<Record<string, unknown>>;
      return Array.isArray(opts)
        ? opts.map((o) => ({
            value: String(o.value ?? o.name ?? ''),
            label: o.label ? String(o.label) : undefined,
          }))
        : [];
    },

    async commitAction({ token, overrides }): Promise<CommitActionResult> {
      const res = await callMcpTool('a2f_commit_action', { token, overrides });
      const sc = (res.structuredContent ?? {}) as Record<string, unknown>;
      return {
        ok: !res.isError && sc.ok !== false,
        message: sc.message as string | undefined,
        doctype: sc.doctype as string | undefined,
        docname: sc.docname as string | undefined,
        docstatus: typeof sc.docstatus === 'number' ? sc.docstatus : undefined,
        surfaceMessages: (sc.messages ?? sc.surface) as unknown[] | undefined,
        error: res.isError ? ((sc.error as string | undefined) ?? 'Commit failed') : undefined,
      };
    },

    async fetchRecordDetail({ doctype, docname, cursor }): Promise<unknown> {
      const res = await callMcpTool('a2f_fetch_record_detail', { doctype, docname, cursor });
      return res.structuredContent;
    },

    async openLink(url: string): Promise<void> {
      if (/^https?:\/\//i.test(url) && typeof window !== 'undefined') {
        window.open(url, '_blank', 'noopener,noreferrer');
      }
    },
  };
}

registerErpNextComponents();
