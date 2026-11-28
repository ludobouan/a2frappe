import { afterEach, describe, expect, it, vi } from 'vitest';
import type { ActionPayload } from '@a2ui/web_core';
import { A2fSurfaceHost } from '../src/surface-host.js';
import '../src/surface-host.js';
import {
  createMockErpBridge,
  documentInboxMessages,
  mfgBackflushMessages,
  workspaceShowcaseMessages,
} from '../src/mocks/workflows.js';

async function settleTree(node: Node): Promise<void> {
  const el = node as HTMLElement & { updateComplete?: Promise<boolean> };
  if (el.updateComplete) {
    await el.updateComplete;
  }
  if (el.shadowRoot) {
    await settleTree(el.shadowRoot);
  }
  for (const child of Array.from(node.childNodes)) {
    await settleTree(child);
  }
}

describe('Smart ERP 12-Component Catalog DOM & Interaction Tests', () => {
  const mounted: HTMLElement[] = [];

  afterEach(() => {
    while (mounted.length > 0) {
      mounted.pop()?.remove();
    }
  });

  async function mountHost(messages: unknown[], bridge = createMockErpBridge()) {
    const host = document.createElement('a2f-surface-host') as A2fSurfaceHost;
    mounted.push(host);
    host.bridge = bridge;
    host.messages = structuredClone(messages);
    document.body.appendChild(host);
    await settleTree(host);
    await settleTree(host);
    return host;
  }

  it('renders Document Inbox Reconciliation Card components & handles ErpMatchRow override', async () => {
    const actions: ActionPayload[] = [];
    const host = await mountHost(documentInboxMessages);
    host.addEventListener('a2f-surface-action', (e: Event) => {
      actions.push((e as CustomEvent<{ action: ActionPayload }>).detail.action);
    });

    const surface = host.shadowRoot?.querySelector('a2ui-surface');
    expect(surface).not.toBeNull();

    expect(surface?.querySelector('a2f-erp-status-banner')?.shadowRoot?.textContent).toContain(
      'Price Variance Detected',
    );
    expect(surface?.querySelectorAll('a2f-erp-kpi-card').length).toBe(3);
    expect(surface?.querySelectorAll('a2f-erp-match-row').length).toBe(2);
    expect(surface?.querySelector('a2f-erp-field')?.shadowRoot?.querySelector('input')).not.toBeNull();
    expect(surface?.querySelector('a2f-erp-diff-view')?.shadowRoot?.textContent).toContain(
      'RM-Aluminum-Plate Unit Rate',
    );
    expect(surface?.querySelector('a2f-erp-print-preview')?.shadowRoot?.textContent).toContain(
      'NEW-PINV-DRAFT',
    );
    expect(surface?.querySelector('a2f-erp-action-bar')).not.toBeNull();

    // Override Supplier match
    const supplierMatch = surface?.querySelector('a2f-erp-match-row');
    const select = supplierMatch?.shadowRoot?.querySelector('select') as HTMLSelectElement;
    select.value = 'Apex Components Inc';
    select.dispatchEvent(new Event('change'));
    await settleTree(host);

    expect(actions.some((a) => a.name === 'erp_match_override')).toBe(true);
  });

  it('renders Manufacturing Backflush Card: ErpChildTable edits + totals and pure inline SVG ErpChart', async () => {
    const host = await mountHost(mfgBackflushMessages);
    const surface = host.shadowRoot?.querySelector('a2ui-surface');

    const childTable = surface?.querySelector('a2f-erp-child-table');
    expect(childTable).not.toBeNull();
    const tfoot = childTable?.shadowRoot?.querySelector('tfoot');
    expect(tfoot?.textContent).toContain('Total');

    // Add row via button
    const addBtn = Array.from(childTable?.shadowRoot?.querySelectorAll('button') ?? []).find((b) =>
      b.textContent?.includes('Add Row'),
    );
    expect(addBtn).toBeDefined();
    addBtn?.click();
    await settleTree(host);
    expect(childTable?.shadowRoot?.querySelectorAll('tbody tr').length).toBe(3);

    // Pure inline SVG chart with zero external URLs
    const chart = surface?.querySelector('a2f-erp-chart');
    const svg = chart?.shadowRoot?.querySelector('svg');
    expect(svg).not.toBeNull();
    expect(chart?.shadowRoot?.querySelectorAll('rect.bar-rect').length).toBe(6);
  });

  it('renders Workspace Showcase: ErpField Link search, ErpRecordList sort (aria-sort on th), ErpKanban & ErpTimeline', async () => {
    const bridge = createMockErpBridge();
    const resolveSpy = vi.spyOn(bridge, 'resolveLink');
    const actions: ActionPayload[] = [];

    const host = await mountHost(workspaceShowcaseMessages, bridge);
    host.addEventListener('a2f-surface-action', (e: Event) => {
      actions.push((e as CustomEvent<{ action: ActionPayload }>).detail.action);
    });

    const surface = host.shadowRoot?.querySelector('a2ui-surface');

    // ErpField Link search
    const linkField = surface?.querySelector('a2f-erp-field');
    const combobox = linkField?.shadowRoot?.querySelector('input[role="combobox"]') as HTMLInputElement;
    expect(combobox).not.toBeNull();
    combobox.dispatchEvent(new Event('focus'));
    await new Promise((r) => setTimeout(r, 20));
    await settleTree(host);
    expect(resolveSpy).toHaveBeenCalledWith(expect.objectContaining({ doctype: 'Supplier' }));

    // ErpRecordList sorting
    const recordList = surface?.querySelector('a2f-erp-record-list');
    const sortButtons = recordList?.shadowRoot?.querySelectorAll('thead th button');
    expect(sortButtons?.length).toBeGreaterThan(0);
    const firstHeader = sortButtons?.[0].closest('th');
    expect(firstHeader?.hasAttribute('aria-sort')).toBe(false);
    (sortButtons?.[0] as HTMLButtonElement).click();
    await settleTree(host);
    expect(firstHeader?.getAttribute('aria-sort')).toBe('ascending');
    (sortButtons?.[0] as HTMLButtonElement).click();
    await settleTree(host);
    expect(firstHeader?.getAttribute('aria-sort')).toBe('descending');

    // ErpKanban card selection
    const kanban = surface?.querySelector('a2f-erp-kanban');
    const firstCard = kanban?.shadowRoot?.querySelector('button.k-card') as HTMLButtonElement;
    expect(firstCard).not.toBeNull();
    firstCard.click();
    await settleTree(host);
    expect(actions.some((a) => a.name === 'select_card')).toBe(true);

    // ErpTimeline chronological items
    const timeline = surface?.querySelector('a2f-erp-timeline');
    expect(timeline?.shadowRoot?.querySelectorAll('ol.timeline-list li').length).toBe(2);
  });

  it('invokes bridge.commitAction with empty overrides when unedited, and only dirty DocType fields when edited', async () => {
    const bridge = createMockErpBridge();
    const commitSpy = vi.spyOn(bridge, 'commitAction');

    const host = await mountHost(documentInboxMessages, bridge);
    const surface = host.shadowRoot?.querySelector('a2ui-surface');
    const actionBar = surface?.querySelector('a2f-erp-action-bar');
    expect(actionBar).not.toBeNull();

    // Mock HTMLDialogElement.showModal in JSDOM (not natively implemented in jsdom)
    const dialog = actionBar?.shadowRoot?.querySelector('dialog') as HTMLDialogElement;
    dialog.showModal = () => {
      dialog.setAttribute('open', '');
    };

    const primaryBtn = actionBar?.shadowRoot?.querySelector('button.a2f-btn--primary') as HTMLButtonElement;
    expect(primaryBtn.textContent).toContain('Create Draft Purchase Invoice');

    // 1. Unedited confirm -> overrides MUST be {} (no UI display keys like diffs, voucher_header, etc.)
    primaryBtn.click();
    await settleTree(host);
    dialog.returnValue = 'confirm';
    dialog.dispatchEvent(new Event('close'));
    await new Promise((r) => setTimeout(r, 10));
    await settleTree(host);

    expect(commitSpy).toHaveBeenCalledTimes(1);
    expect(commitSpy).toHaveBeenCalledWith({
      token: 'wg-demo-inbox-token-001',
      overrides: {},
    });
    expect(actionBar?.shadowRoot?.textContent).toContain('Created Draft Purchase Invoice');

    // 2. Edit bill_no (ErpField) and supplier (ErpMatchRow) -> overrides MUST contain ONLY those dirty fields
    const billInput = surface?.querySelector('a2f-erp-field')?.shadowRoot?.querySelector('input') as HTMLInputElement;
    billInput.value = 'INV-UPDATED-99';
    billInput.dispatchEvent(new Event('input'));

    const supplierSelect = surface?.querySelector('a2f-erp-match-row')?.shadowRoot?.querySelector('select') as HTMLSelectElement;
    supplierSelect.value = 'Apex Components Inc';
    supplierSelect.dispatchEvent(new Event('change'));
    await settleTree(host);

    primaryBtn.click();
    await settleTree(host);
    dialog.returnValue = 'confirm';
    dialog.dispatchEvent(new Event('close'));
    await new Promise((r) => setTimeout(r, 10));
    await settleTree(host);

    expect(commitSpy).toHaveBeenCalledTimes(2);
    expect(commitSpy).toHaveBeenLastCalledWith({
      token: 'wg-demo-inbox-token-001',
      overrides: {
        bill_no: 'INV-UPDATED-99',
        supplier: 'Apex Components Inc',
      },
    });
  });
});
