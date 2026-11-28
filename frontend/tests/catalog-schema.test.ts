import { describe, expect, it } from 'vitest';
import {
  AgentToRendererMessageSchema,
  RendererToAgentMessageSchema,
  SpecVersion,
} from '@a2ui/web_core/v1_0';
import {
  BASIC_CATALOG_ID,
  ERPNEXT_CATALOG_ID,
  ERP_COMPONENT_NAMES,
  createErpMessageProcessor,
  erpnextCatalog,
} from '../src/catalog/erpnext-catalog.js';
import {
  documentInboxMessages,
  mfgBackflushMessages,
  workspaceShowcaseMessages,
} from '../src/mocks/workflows.js';

describe('Frappe Espresso Catalog & A2UI v1.0 Schemas', () => {
  it('registers all 12 Smart ERP components under the v1.0 catalog ID', () => {
    expect(ERPNEXT_CATALOG_ID).toBe('https://a2frappe.org/catalogs/erpnext/v1/catalog.json');
    expect(BASIC_CATALOG_ID).toBe('https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json');
    expect(SpecVersion.V1_0).toBe('1.0');
    expect(erpnextCatalog.protocolVersion).toBe('1.0');
    expect(ERP_COMPONENT_NAMES).toEqual([
      'ErpField',
      'ErpChildTable',
      'ErpRecordList',
      'ErpMatchRow',
      'ErpActionBar',
      'ErpDiffView',
      'ErpKpiCard',
      'ErpStatusBanner',
      'ErpChart',
      'ErpKanban',
      'ErpTimeline',
      'ErpPrintPreview',
    ]);
    for (const name of ERP_COMPONENT_NAMES) {
      expect(erpnextCatalog.components.has(name)).toBe(true);
    }
  });

  it('validates Document Inbox, Manufacturing Backflush, and Workspace mock payloads against AgentToRendererMessageSchema', () => {
    for (const msg of [
      ...documentInboxMessages,
      ...mfgBackflushMessages,
      ...workspaceShowcaseMessages,
    ]) {
      const parsed = AgentToRendererMessageSchema.safeParse(msg);
      expect(parsed.success, parsed.success ? '' : JSON.stringify(parsed.error.issues)).toBe(true);
    }
  });

  it('processes all three workflow payloads cleanly through MessageProcessor', () => {
    const processor = createErpMessageProcessor();
    processor.processMessages([
      ...documentInboxMessages,
      ...mfgBackflushMessages,
      ...workspaceShowcaseMessages,
    ] as Parameters<typeof processor.processMessages>[0]);

    expect(processor.getSurface('inbox-reconcile-1')).toBeDefined();
    expect(processor.getSurface('mfg-backflush-1')).toBeDefined();
    expect(processor.getSurface('workspace-overview-1')).toBeDefined();
    processor.dispose();
  });

  it('rejects non-1.0 version literals like "v1.0" and unknown components', () => {
    const processor = createErpMessageProcessor();
    const errors = processor.processMessagesWithErrors([
      {
        version: 'v1.0',
        createSurface: {
          surfaceId: 'bad-version',
          catalogId: ERPNEXT_CATALOG_ID,
          components: [{ id: 'root', component: 'ErpKpiCard', label: 'X', value: 1 }],
        },
      },
    ]);
    expect(errors.length).toBeGreaterThan(0);

    const unknownErrors = processor.processMessagesWithErrors([
      {
        version: '1.0',
        createSurface: {
          surfaceId: 'bad-comp',
          catalogId: ERPNEXT_CATALOG_ID,
          components: [{ id: 'root', component: 'EvilHtmlWidget', html: '<script>1</script>' }],
        },
      },
    ]);
    expect(unknownErrors.length).toBeGreaterThan(0);
    processor.dispose();
  });

  it('validates outbound RendererToAgentMessageSchema action envelopes', () => {
    const outbound = {
      version: '1.0',
      action: {
        name: 'commit',
        surfaceId: 'inbox-reconcile-1',
        sourceComponentId: 'action_bar',
        timestamp: new Date().toISOString(),
        context: { writeGateToken: 'wg-demo-inbox-token-001' },
      },
    };
    expect(RendererToAgentMessageSchema.safeParse(outbound).success).toBe(true);
  });
});
