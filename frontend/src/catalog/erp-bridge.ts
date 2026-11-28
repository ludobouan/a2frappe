/**
 * Host & Server Bridge abstraction used by Smart ERP components.
 * Decouples components from @modelcontextprotocol/ext-apps App instance so the
 * exact same catalog works inside MCP Apps iframes, Frappe Desk, and Vitest/Playground.
 */

export interface LinkOption {
  value: string;
  label?: string;
  description?: string;
}

export interface HostCapabilitiesSummary {
  serverTools: boolean;
  message: boolean;
  updateModelContext: boolean;
  openLinks: boolean;
}

export interface CommitActionRequest {
  token: string;
  overrides?: Record<string, unknown>;
}

export interface CommitActionResult {
  ok: boolean;
  message?: string;
  doctype?: string;
  docname?: string;
  docstatus?: number;
  surfaceMessages?: unknown[];
  error?: string;
}

export interface ResolveLinkRequest {
  doctype: string;
  txt?: string;
  filters?: Record<string, unknown>;
  limit?: number;
}

export interface FetchRecordDetailRequest {
  doctype: string;
  docname: string;
  cursor?: string;
}

export interface ErpBridge {
  getCapabilities(): HostCapabilitiesSummary;
  resolveLink(req: ResolveLinkRequest): Promise<LinkOption[]>;
  commitAction(req: CommitActionRequest): Promise<CommitActionResult>;
  fetchRecordDetail?(req: FetchRecordDetailRequest): Promise<unknown>;
  sendMessage?(text: string): Promise<void>;
  updateModelContext?(text: string): Promise<void>;
  openLink?(url: string): Promise<void>;
}

const surfaceBridges = new Map<string, ErpBridge>();
let defaultBridge: ErpBridge | undefined;
const surfaceOverrides = new Map<string, Map<string, unknown>>();
const DEFAULT_OVERRIDE_KEY = '__default__';

export function recordSurfaceOverride(
  surfaceId: string | undefined,
  fieldname: string,
  value: unknown,
): void {
  if (!fieldname) return;
  const key = surfaceId || DEFAULT_OVERRIDE_KEY;
  let map = surfaceOverrides.get(key);
  if (!map) {
    map = new Map<string, unknown>();
    surfaceOverrides.set(key, map);
  }
  map.set(fieldname, value);
}

export function getSurfaceOverrides(surfaceId: string | undefined): Record<string, unknown> {
  const map = surfaceOverrides.get(surfaceId || DEFAULT_OVERRIDE_KEY);
  if (!map || map.size === 0) return {};
  return Object.fromEntries(map.entries());
}

export function clearSurfaceOverrides(surfaceId?: string): void {
  if (surfaceId) {
    surfaceOverrides.delete(surfaceId);
    return;
  }
  surfaceOverrides.clear();
}

export function setErpBridge(bridge: ErpBridge | undefined, surfaceId?: string): void {
  if (surfaceId) {
    if (bridge) {
      surfaceBridges.set(surfaceId, bridge);
    } else {
      surfaceBridges.delete(surfaceId);
    }
    return;
  }
  defaultBridge = bridge;
}

export function getErpBridge(surfaceId?: string): ErpBridge | undefined {
  if (surfaceId && surfaceBridges.has(surfaceId)) {
    return surfaceBridges.get(surfaceId);
  }
  return defaultBridge;
}

export function clearErpBridges(): void {
  surfaceBridges.clear();
  surfaceOverrides.clear();
  defaultBridge = undefined;
}
