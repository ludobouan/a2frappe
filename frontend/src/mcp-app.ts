import './styles/espresso-tokens.css';
import {
  App,
  applyDocumentTheme,
  applyHostFonts,
  applyHostStyleVariables,
  type McpUiHostCapabilities,
  type McpUiHostContext,
} from '@modelcontextprotocol/ext-apps/app-with-deps';
import type {
  CommitActionResult,
  ErpBridge,
  HostCapabilitiesSummary,
  LinkOption,
} from './catalog/erp-bridge.js';
import './surface-host.js';
import type { A2fSurfaceHost } from './surface-host.js';

export interface McpAppLike {
  ontoolinput?: ((params: { arguments?: Record<string, unknown> }) => void) | undefined;
  ontoolresult?: ((params: {
    content?: Array<{ type: string; text?: string }>;
    structuredContent?: Record<string, unknown>;
    isError?: boolean;
  }) => void) | undefined;
  ontoolcancelled?: ((params: { reason?: string }) => void) | undefined;
  onhostcontextchanged?: ((ctx: McpUiHostContext) => void) | undefined;
  connect(): Promise<void>;
  getHostContext(): McpUiHostContext | undefined;
  getHostCapabilities(): McpUiHostCapabilities | undefined;
  callServerTool(params: { name: string; arguments?: Record<string, unknown> }): Promise<{
    content?: Array<{ type: string; text?: string }>;
    structuredContent?: Record<string, unknown>;
    isError?: boolean;
  }>;
  sendMessage?(params: {
    role: 'user';
    content: Array<{ type: 'text'; text: string }>;
  }): Promise<unknown>;
  updateModelContext?(params: {
    content?: Array<{ type: 'text'; text: string }>;
  }): Promise<unknown>;
  openLink?(params: { url: string }): Promise<unknown>;
}

export interface McpAppRuntime {
  app: McpAppLike;
  host: A2fSurfaceHost;
  bridge: ErpBridge;
}

export function extractA2uiMessages(
  structuredContent: Record<string, unknown> | undefined,
): unknown[] {
  if (!structuredContent || typeof structuredContent !== 'object') {
    return [];
  }
  if (Array.isArray(structuredContent.messages)) {
    return structuredContent.messages;
  }
  if (Array.isArray(structuredContent.surface)) {
    return structuredContent.surface;
  }
  if (Array.isArray(structuredContent.a2ui)) {
    return structuredContent.a2ui;
  }
  return [];
}

export function applyHostContext(ctx: McpUiHostContext | undefined): void {
  if (!ctx) return;
  if (ctx.theme) {
    applyDocumentTheme(ctx.theme);
  }
  if (ctx.styles?.variables) {
    applyHostStyleVariables(ctx.styles.variables);
  }
  if (ctx.styles?.css?.fonts) {
    applyHostFonts(ctx.styles.css.fonts);
  }
}

export function summarizeCapabilities(
  caps: McpUiHostCapabilities | undefined,
): HostCapabilitiesSummary {
  return {
    serverTools: Boolean(caps?.serverTools),
    message: Boolean(caps?.message),
    updateModelContext: Boolean(caps?.updateModelContext),
    openLinks: Boolean(caps?.openLinks),
  };
}

export function createMcpErpBridge(
  app: McpAppLike,
  host: A2fSurfaceHost,
): ErpBridge {
  return {
    getCapabilities(): HostCapabilitiesSummary {
      return summarizeCapabilities(app.getHostCapabilities());
    },

    async resolveLink({ doctype, txt = '', filters, limit = 15 }): Promise<LinkOption[]> {
      const result = await app.callServerTool({
        name: 'a2f_resolve_link',
        arguments: { doctype, txt, filters, limit },
      });
      if (result.isError) {
        return [];
      }
      const sc = result.structuredContent as Record<string, unknown> | undefined;
      const rawOptions = (sc?.options ?? sc?.results ?? []) as Array<Record<string, unknown>>;
      if (!Array.isArray(rawOptions)) return [];
      return rawOptions.map((item) => ({
        value: String(item.value ?? item.name ?? ''),
        label: item.label ? String(item.label) : item.description ? String(item.description) : undefined,
      }));
    },

    async commitAction({ token, overrides }): Promise<CommitActionResult> {
      const result = await app.callServerTool({
        name: 'a2f_commit_action',
        arguments: { token, overrides },
      });
      const sc = (result.structuredContent ?? {}) as Record<string, unknown>;
      const messages = extractA2uiMessages(sc);
      if (messages.length > 0) {
        host.applyMessages(messages);
      }
      const textMsg = result.content?.find((c) => c.type === 'text')?.text;
      if (result.isError) {
        return {
          ok: false,
          error: (sc.error as string | undefined) ?? textMsg ?? 'Action rejected by server',
          surfaceMessages: messages,
        };
      }
      return {
        ok: sc.ok !== false,
        message: (sc.message as string | undefined) ?? textMsg,
        doctype: sc.doctype as string | undefined,
        docname: sc.docname as string | undefined,
        docstatus: typeof sc.docstatus === 'number' ? sc.docstatus : undefined,
        surfaceMessages: messages,
      };
    },

    async fetchRecordDetail({ doctype, docname, cursor }): Promise<unknown> {
      const result = await app.callServerTool({
        name: 'a2f_fetch_record_detail',
        arguments: { doctype, docname, cursor },
      });
      const sc = result.structuredContent;
      const messages = extractA2uiMessages(sc);
      if (messages.length > 0) {
        host.applyMessages(messages);
      }
      return sc;
    },

    async sendMessage(text: string): Promise<void> {
      if (!app.getHostCapabilities()?.message || !app.sendMessage) return;
      await app.sendMessage({
        role: 'user',
        content: [{ type: 'text', text }],
      });
    },

    async updateModelContext(text: string): Promise<void> {
      if (!app.getHostCapabilities()?.updateModelContext || !app.updateModelContext) return;
      await app.updateModelContext({
        content: text ? [{ type: 'text', text }] : [],
      });
    },

    async openLink(url: string): Promise<void> {
      if (!app.getHostCapabilities()?.openLinks || !app.openLink) return;
      if (!/^https?:\/\//i.test(url)) return;
      await app.openLink({ url });
    },
  };
}

/**
 * Bootstraps the MCP App lifecycle cleanly:
 * 1. Creates <a2f-surface-host> inside container
 * 2. Registers all notification handlers BEFORE await app.connect()
 * 3. Applies initial host theme & style variables + wires capability-gated bridge
 */
export async function initMcpApp(
  container: HTMLElement,
  customApp?: McpAppLike,
): Promise<McpAppRuntime> {
  const host = document.createElement('a2f-surface-host') as A2fSurfaceHost;
  container.replaceChildren(host);

  const app: McpAppLike =
    customApp ??
    (new App({ name: 'a2frappe', version: '0.1.0' }, {}) as unknown as McpAppLike);

  const bridge = createMcpErpBridge(app, host);
  host.bridge = bridge;

  // MANDATORY: Register all handlers BEFORE await app.connect()
  app.ontoolinput = (params) => {
    const args = params?.arguments;
    const hint = args && Object.keys(args).length > 0 ? JSON.stringify(args) : '';
    host.errorText = '';
    host.loading = true;
    host.loadingLabel = hint ? `Preparing ERPNext surface…` : 'Loading ERPNext workspace…';
  };

  app.ontoolresult = (result) => {
    host.loading = false;
    if (result?.isError) {
      const text = result.content?.find((c) => c.type === 'text')?.text;
      host.errorText = text || 'Tool execution returned an error.';
      return;
    }
    const messages = extractA2uiMessages(result?.structuredContent);
    if (messages.length > 0) {
      host.errorText = '';
      host.messages = messages;
    } else {
      const fallbackText = result?.content?.find((c) => c.type === 'text')?.text;
      if (fallbackText) {
        host.errorText = '';
        host.summaryTitle = fallbackText;
      }
    }
  };

  app.ontoolcancelled = (params) => {
    host.loading = false;
    host.errorText = params?.reason
      ? `Tool call cancelled: ${params.reason}`
      : 'Tool call cancelled.';
  };

  app.onhostcontextchanged = (ctx) => {
    applyHostContext(ctx);
  };

  await app.connect();

  const initialCtx = app.getHostContext();
  applyHostContext(initialCtx);
  host.requestUpdate();

  return { app, host, bridge };
}

if (typeof document !== 'undefined') {
  const root = document.getElementById('app');
  if (root) {
    void initMcpApp(root).catch((err) => {
      const host = root.querySelector('a2f-surface-host') as A2fSurfaceHost | null;
      if (host) {
        host.loading = false;
        host.errorText = err instanceof Error ? err.message : 'Failed to connect MCP App';
      }
    });
  }
}
