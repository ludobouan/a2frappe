import { afterEach, describe, expect, it, vi } from 'vitest';
import { initMcpApp, type McpAppLike } from '../src/mcp-app.js';
import { documentInboxMessages } from '../src/mocks/workflows.js';

describe('MCP App SEP-1865 Lifecycle & Capability Gating', () => {
  let container: HTMLDivElement | undefined;

  afterEach(() => {
    container?.remove();
    container = undefined;
    document.documentElement.removeAttribute('data-theme');
  });

  it('registers all handlers BEFORE connect(), applies host theme/styles, and gates capabilities', async () => {
    container = document.createElement('div');
    document.body.appendChild(container);

    const eventsOrder: string[] = [];
    let currentCapabilities: Record<string, unknown> = {
      serverTools: {},
    };
    let currentContext: Record<string, unknown> = {
      theme: 'dark',
      styles: {
        variables: {
          '--color-background-primary': '#111111',
          '--color-text-primary': '#f5f5f5',
          '--font-sans': '"Inter", sans-serif',
        },
      },
    };

    const callServerTool = vi.fn(async ({ name, arguments: args }) => {
      if (name === 'a2f_resolve_link') {
        return {
          structuredContent: {
            options: [{ value: 'Apex Electronics Ltd', label: 'SUP-0001' }],
          },
        };
      }
      if (name === 'a2f_commit_action') {
        return {
          structuredContent: {
            ok: true,
            doctype: 'Purchase Invoice',
            docname: 'ACC-PINV-2026-0099',
            message: 'Created ACC-PINV-2026-0099',
          },
          content: [{ type: 'text', text: `Committed ${String(args?.token ?? '')}` }],
        };
      }
      return { structuredContent: {} };
    });

    const sendMessage = vi.fn(async () => ({}));
    const updateModelContext = vi.fn(async () => ({}));

    let toolInputCb: McpAppLike['ontoolinput'];
    let toolResultCb: McpAppLike['ontoolresult'];
    let toolCancelCb: McpAppLike['ontoolcancelled'];
    let hostCtxCb: McpAppLike['onhostcontextchanged'];

    const mockApp: McpAppLike = {
      set ontoolinput(fn) {
        toolInputCb = fn;
        eventsOrder.push('set:ontoolinput');
      },
      get ontoolinput() {
        return toolInputCb;
      },
      set ontoolresult(fn) {
        toolResultCb = fn;
        eventsOrder.push('set:ontoolresult');
      },
      get ontoolresult() {
        return toolResultCb;
      },
      set ontoolcancelled(fn) {
        toolCancelCb = fn;
        eventsOrder.push('set:ontoolcancelled');
      },
      get ontoolcancelled() {
        return toolCancelCb;
      },
      set onhostcontextchanged(fn) {
        hostCtxCb = fn;
        eventsOrder.push('set:onhostcontextchanged');
      },
      get onhostcontextchanged() {
        return hostCtxCb;
      },
      async connect() {
        eventsOrder.push('connect');
      },
      getHostContext() {
        return currentContext as ReturnType<McpAppLike['getHostContext']>;
      },
      getHostCapabilities() {
        return currentCapabilities as ReturnType<McpAppLike['getHostCapabilities']>;
      },
      callServerTool,
      sendMessage,
      updateModelContext,
    };

    const { host, bridge } = await initMcpApp(container, mockApp);

    // 1. Handlers MUST be registered before connect()
    const connectIdx = eventsOrder.indexOf('connect');
    expect(connectIdx).toBeGreaterThanOrEqual(4);
    expect(eventsOrder.indexOf('set:ontoolinput')).toBeLessThan(connectIdx);
    expect(eventsOrder.indexOf('set:ontoolresult')).toBeLessThan(connectIdx);
    expect(eventsOrder.indexOf('set:ontoolcancelled')).toBeLessThan(connectIdx);
    expect(eventsOrder.indexOf('set:onhostcontextchanged')).toBeLessThan(connectIdx);

    // 2. Initial theme & host CSS variables applied
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
    expect(document.documentElement.style.getPropertyValue('--color-background-primary')).toBe('#111111');

    // 3. Live host context change updates theme & CSS variables
    hostCtxCb?.({
      theme: 'light',
      styles: {
        variables: {
          '--color-background-primary': '#ffffff',
        },
      },
    } as Parameters<NonNullable<McpAppLike['onhostcontextchanged']>>[0]);
    expect(document.documentElement.getAttribute('data-theme')).toBe('light');
    expect(document.documentElement.style.getPropertyValue('--color-background-primary')).toBe('#ffffff');

    // 4. Capability gating: global view lacks message & updateModelContext
    await bridge.sendMessage?.('should be gated');
    await bridge.updateModelContext?.('should be gated');
    expect(sendMessage).not.toHaveBeenCalled();
    expect(updateModelContext).not.toHaveBeenCalled();

    // When capabilities exist, sendMessage & updateModelContext work
    currentCapabilities = {
      serverTools: {},
      message: {},
      updateModelContext: {},
    };
    await bridge.sendMessage?.('Hello conversation');
    await bridge.updateModelContext?.('Selected doc');
    expect(sendMessage).toHaveBeenCalledTimes(1);
    expect(updateModelContext).toHaveBeenCalledTimes(1);

    // 5. Tool input -> loading, tool result -> surface messages, tool cancelled -> errorText
    toolInputCb?.({ arguments: { doctype: 'Purchase Invoice' } });
    expect(host.loading).toBe(true);

    toolResultCb?.({ structuredContent: { messages: documentInboxMessages } });
    expect(host.loading).toBe(false);
    expect(host.messages.length).toBe(1);

    // 6. Server tool calls (a2f_resolve_link + a2f_commit_action)
    const linkOpts = await bridge.resolveLink({ doctype: 'Supplier', txt: 'Apex' });
    expect(linkOpts).toEqual([{ value: 'Apex Electronics Ltd', label: 'SUP-0001' }]);
    expect(callServerTool).toHaveBeenCalledWith({
      name: 'a2f_resolve_link',
      arguments: { doctype: 'Supplier', txt: 'Apex', filters: undefined, limit: 15 },
    });

    const commitRes = await bridge.commitAction({
      token: 'wg-123',
      overrides: { bill_no: 'INV-9' },
    });
    expect(commitRes.ok).toBe(true);
    expect(commitRes.docname).toBe('ACC-PINV-2026-0099');
    expect(callServerTool).toHaveBeenCalledWith({
      name: 'a2f_commit_action',
      arguments: { token: 'wg-123', overrides: { bill_no: 'INV-9' } },
    });

    toolCancelCb?.({ reason: 'User aborted' });
    expect(host.loading).toBe(false);
    expect(host.errorText).toContain('User aborted');
  });
});
