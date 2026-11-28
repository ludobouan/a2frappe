import {
  Catalog,
  MessageProcessor,
  STRICT_VALIDATION,
  type ActionListener,
  type MessageProcessorOptions,
} from '@a2ui/web_core';
import { basicCatalog } from '@a2ui/web_core/catalogs/basic/v1';
import { registerUniversalElement, type WebComponentImplementation } from '@a2ui/web_core/universal';
import {
  ErpActionBarImpl,
  ErpChartImpl,
  ErpChildTableImpl,
  ErpDiffViewImpl,
  ErpFieldImpl,
  ErpKanbanImpl,
  ErpKpiCardImpl,
  ErpMatchRowImpl,
  ErpPrintPreviewImpl,
  ErpRecordListImpl,
  ErpStatusBannerImpl,
  ErpTimelineImpl,
} from '../components/index.js';

export const ERPNEXT_CATALOG_ID = 'https://a2frappe.org/catalogs/erpnext/v1/catalog.json';
export const BASIC_CATALOG_ID = basicCatalog.id;
export const A2UI_WIRE_VERSION = '1.0' as const;

export const ERP_COMPONENTS: readonly WebComponentImplementation[] = [
  ErpFieldImpl,
  ErpChildTableImpl,
  ErpRecordListImpl,
  ErpMatchRowImpl,
  ErpActionBarImpl,
  ErpDiffViewImpl,
  ErpKpiCardImpl,
  ErpStatusBannerImpl,
  ErpChartImpl,
  ErpKanbanImpl,
  ErpTimelineImpl,
  ErpPrintPreviewImpl,
];

export const ERP_COMPONENT_NAMES = ERP_COMPONENTS.map((c) => c.name);

let registered = false;

/**
 * Idempotently registers all 12 Frappe Espresso Smart ERP custom elements
 * plus A2uiSurface and basic catalog elements in customElements.
 */
export function registerErpNextComponents(): void {
  if (typeof customElements === 'undefined') return;
  if (!registered) {
    basicCatalog.components.forEach((comp) => {
      try {
        registerUniversalElement(comp);
      } catch {
        // Ignore if already registered by another bundle
      }
    });
    registered = true;
  }
  for (const comp of ERP_COMPONENTS) {
    registerUniversalElement(comp);
  }
}

export const erpnextCatalog = new Catalog<WebComponentImplementation>(
  ERPNEXT_CATALOG_ID,
  '1.0',
  ERP_COMPONENTS,
  [],
  {
    title: 'Frappe Espresso ERPNext Catalog',
    description:
      '12 Smart ERP Lego blocks for Frappe/ERPNext v16 surfaces built on @a2ui/lit.',
  },
);

export function createErpMessageProcessor(
  actionHandler?: ActionListener,
  options?: MessageProcessorOptions,
): MessageProcessor<WebComponentImplementation> {
  registerErpNextComponents();
  return new MessageProcessor<WebComponentImplementation>(
    [erpnextCatalog, basicCatalog],
    actionHandler,
    {
      version: '1.0',
      validationConfig: STRICT_VALIDATION,
      ...options,
    },
  );
}

export function exportCatalogJson(): Record<string, unknown> {
  return erpnextCatalog.toJson();
}
