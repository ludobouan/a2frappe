import type { CommitActionResult, ErpBridge, LinkOption } from '../catalog/erp-bridge.js';
import { BASIC_CATALOG_ID, ERPNEXT_CATALOG_ID } from '../catalog/erpnext-catalog.js';

export const documentInboxMessages = [
  {
    version: '1.0',
    createSurface: {
      surfaceId: 'inbox-reconcile-1',
      catalogId: ERPNEXT_CATALOG_ID,
      sendDataModel: true,
      dataModel: {
        supplier: 'Apex Electronics Ltd',
        bill_no: 'INV-APEX-2026-0891',
        bill_date: '2026-11-24',
        grand_total: 4820.0,
        matched_po: 'PUR-ORD-2026-0042',
        item_match_1: 'RM-Aluminum-Plate',
        diffs: [
          {
            field: 'rate',
            label: 'RM-Aluminum-Plate Unit Rate',
            before: '42.00 USD',
            after: '44.50 USD',
            severity: 'warning',
          },
          {
            field: 'qty',
            label: 'RM-Aluminum-Plate Qty',
            before: '100 Nos',
            after: '100 Nos',
            severity: 'success',
          },
          {
            field: 'freight',
            label: 'Shipping & Handling',
            before: '0.00 USD',
            after: '370.00 USD',
            severity: 'info',
          },
        ],
        voucher_header: {
          Supplier: 'Apex Electronics Ltd',
          'Bill No': 'INV-APEX-2026-0891',
          'Against PO': 'PUR-ORD-2026-0042',
          Company: 'A2Frappe Demo Manufacturing',
        },
        voucher_lines: [
          { Item: 'RM-Aluminum-Plate', Qty: 100, Rate: 44.5, Amount: 4450.0 },
          { Item: 'Freight & Forwarding', Qty: 1, Rate: 370.0, Amount: 370.0 },
        ],
        voucher_totals: [
          { label: 'Net Total', value: 4450.0 },
          { label: 'Shipping Charges', value: 370.0 },
          { label: 'Grand Total', value: 4820.0, bold: true },
        ],
        action_buttons: [
          {
            label: 'Cancel',
            actionName: 'dismiss',
            variant: 'ghost',
          },
          {
            label: 'Create Draft Purchase Invoice',
            actionName: 'commit',
            variant: 'primary',
            requiresConfirm: true,
            confirmTitle: 'Create Draft Purchase Invoice?',
            confirmMessage:
              'Creates a Draft Purchase Invoice linked to PUR-ORD-2026-0042 for Apex Electronics Ltd (USD 4,820.00).',
          },
        ],
      },
      components: [
        {
          id: 'root',
          component: 'Column',
          catalogId: BASIC_CATALOG_ID,
          children: [
            'banner',
            'kpi_row',
            'supplier_match',
            'item_match',
            'bill_field',
            'diff_view',
            'preview',
            'action_bar',
          ],
        },
        {
          id: 'banner',
          component: 'ErpStatusBanner',
          severity: 'warning',
          title: 'Price Variance Detected vs. PO PUR-ORD-2026-0042',
          message: 'No duplicate Supplier Invoice found. Unit rate increased by +5.95% on RM-Aluminum-Plate.',
          details: ['PO Rate: $42.00 · Invoice Rate: $44.50', 'Freight line ($370.00) not present on original PO'],
        },
        {
          id: 'kpi_row',
          component: 'Row',
          catalogId: BASIC_CATALOG_ID,
          children: ['kpi_total', 'kpi_variance', 'kpi_confidence'],
        },
        {
          id: 'kpi_total',
          component: 'ErpKpiCard',
          label: 'Invoice Total',
          value: { '@path': '/grand_total' },
          currency: 'USD',
          delta: '+$620 vs PO',
          trend: 'up',
        },
        {
          id: 'kpi_variance',
          component: 'ErpKpiCard',
          label: 'Rate Variance',
          value: 5.95,
          unit: '%',
          delta: 'Above PO',
          trend: 'down',
        },
        {
          id: 'kpi_confidence',
          component: 'ErpKpiCard',
          label: 'Match Confidence',
          value: 96,
          unit: '%',
          delta: 'High',
          trend: 'up',
          sparkline: [84, 88, 91, 95, 96],
        },
        {
          id: 'supplier_match',
          component: 'ErpMatchRow',
          fieldname: 'supplier',
          sourceLabel: 'Extracted Vendor',
          sourceValue: 'Apex Electronics Ltd.',
          matchedDoctype: 'Supplier',
          matchedValue: { '@path': '/supplier' },
          confidence: 0.98,
          candidates: [
            { value: 'Apex Electronics Ltd', label: 'SUP-0001 · Verified Vendor' },
            { value: 'Apex Components Inc', label: 'SUP-0014 · Secondary' },
          ],
        },
        {
          id: 'item_match',
          component: 'ErpMatchRow',
          sourceLabel: 'Line 1 Description',
          sourceValue: '6061 Aluminum Sheet Plate 2mm',
          matchedDoctype: 'Item',
          matchedValue: { '@path': '/item_match_1' },
          confidence: 0.91,
          candidates: [
            { value: 'RM-Aluminum-Plate', label: 'Raw Material · Stores' },
            { value: 'RM-Steel-Sheet', label: 'Alternate Sheet' },
          ],
        },
        {
          id: 'bill_field',
          component: 'ErpField',
          doctype: 'Purchase Invoice',
          fieldname: 'bill_no',
          fieldtype: 'Data',
          label: 'Supplier Invoice No',
          value: { '@path': '/bill_no' },
          required: true,
        },
        {
          id: 'diff_view',
          component: 'ErpDiffView',
          title: 'PO vs. Extracted Invoice Comparison',
          diffs: { '@path': '/diffs' },
        },
        {
          id: 'preview',
          component: 'ErpPrintPreview',
          doctype: 'Purchase Invoice',
          docname: 'NEW-PINV-DRAFT',
          status: 'Draft Preview',
          currency: 'USD',
          header: { '@path': '/voucher_header' },
          lines: { '@path': '/voucher_lines' },
          totals: { '@path': '/voucher_totals' },
        },
        {
          id: 'action_bar',
          component: 'ErpActionBar',
          writeGateToken: 'wg-demo-inbox-token-001',
          summaryText: 'Ready to create Draft Purchase Invoice for Apex Electronics Ltd ($4,820.00)',
          actions: { '@path': '/action_buttons' },
        },
      ],
    },
  },
];

export const mfgBackflushMessages = [
  {
    version: '1.0',
    createSurface: {
      surfaceId: 'mfg-backflush-1',
      catalogId: ERPNEXT_CATALOG_ID,
      sendDataModel: true,
      dataModel: {
        work_order: 'MFG-WO-2026-0012',
        planned_qty: 50,
        completed_qty: 45,
        yield_pct: 95.7,
        pending_qty: 5,
        columns: [
          { fieldname: 'item_code', label: 'Raw Material', fieldtype: 'Link', readOnly: true },
          { fieldname: 's_warehouse', label: 'Source Warehouse', fieldtype: 'Data', readOnly: true },
          { fieldname: 'required_qty', label: 'BOM Qty', fieldtype: 'Float', readOnly: true },
          { fieldname: 'actual_qty', label: 'Actual Consumed', fieldtype: 'Float' },
          { fieldname: 'available_qty', label: 'Bin Stock', fieldtype: 'Float', readOnly: true },
        ],
        rows: [
          {
            item_code: 'RM-Aluminum-Plate',
            s_warehouse: 'Work In Progress - A2F',
            required_qty: 45,
            actual_qty: 47,
            available_qty: 120,
          },
          {
            item_code: 'RM-M3-Screw',
            s_warehouse: 'Work In Progress - A2F',
            required_qty: 180,
            actual_qty: 185,
            available_qty: 175,
          },
        ],
        chart_labels: ['RM-Aluminum-Plate', 'RM-M3-Screw'],
        chart_series: [
          { name: 'BOM Standard', values: [45, 180] },
          { name: 'Actual Backflush', values: [47, 185] },
          { name: 'Bin Stock', values: [120, 175] },
        ],
        action_buttons: [
          { label: 'Cancel', actionName: 'dismiss', variant: 'ghost' },
          {
            label: 'Create Manufacture Stock Entry',
            actionName: 'commit',
            variant: 'primary',
            requiresConfirm: true,
            confirmTitle: 'Create Manufacture Stock Entry?',
            confirmMessage:
              'Creates Draft Stock Entry (Manufacture) for 45 units of FG-Widget-A on MFG-WO-2026-0012.',
          },
        ],
      },
      components: [
        {
          id: 'root',
          component: 'Column',
          catalogId: BASIC_CATALOG_ID,
          children: ['mfg_banner', 'mfg_kpis', 'mfg_table', 'mfg_chart', 'mfg_actions'],
        },
        {
          id: 'mfg_banner',
          component: 'ErpStatusBanner',
          severity: 'warning',
          title: 'Warehouse Bin Shortage on RM-M3-Screw',
          message: 'Actual consumption (185 Nos) exceeds WIP Bin balance (175 Nos) by 10 Nos.',
          details: [
            'Work Order: MFG-WO-2026-0012 · Finished Item: FG-Widget-A',
            'Includes +2 scrapped RM-Aluminum-Plate units from operator note',
          ],
        },
        {
          id: 'mfg_kpis',
          component: 'Row',
          catalogId: BASIC_CATALOG_ID,
          children: ['kpi_planned', 'kpi_done', 'kpi_yield', 'kpi_pending'],
        },
        {
          id: 'kpi_planned',
          component: 'ErpKpiCard',
          label: 'Planned Qty',
          value: { '@path': '/planned_qty' },
          unit: 'Nos',
        },
        {
          id: 'kpi_done',
          component: 'ErpKpiCard',
          label: 'Completing Now',
          value: { '@path': '/completed_qty' },
          unit: 'Nos',
          trend: 'up',
          delta: '90% of WO',
        },
        {
          id: 'kpi_yield',
          component: 'ErpKpiCard',
          label: 'Material Yield',
          value: { '@path': '/yield_pct' },
          unit: '%',
          trend: 'down',
          delta: '-2 scrap',
        },
        {
          id: 'kpi_pending',
          component: 'ErpKpiCard',
          label: 'Pending After Post',
          value: { '@path': '/pending_qty' },
          unit: 'Nos',
        },
        {
          id: 'mfg_table',
          component: 'ErpChildTable',
          parentDoctype: 'Stock Entry',
          childDoctype: 'Stock Entry Detail',
          fieldname: 'items',
          title: 'BOM Backflush & Scrap Lines',
          columns: { '@path': '/columns' },
          rows: { '@path': '/rows' },
        },
        {
          id: 'mfg_chart',
          component: 'ErpChart',
          chartType: 'bar',
          title: 'BOM Standard vs. Actual vs. Bin Stock',
          labels: { '@path': '/chart_labels' },
          series: { '@path': '/chart_series' },
          unit: 'Nos',
        },
        {
          id: 'mfg_actions',
          component: 'ErpActionBar',
          writeGateToken: 'wg-demo-mfg-token-002',
          summaryText: 'Manufacture Stock Entry · FG-Widget-A × 45 Nos',
          actions: { '@path': '/action_buttons' },
        },
      ],
    },
  },
];

export const workspaceShowcaseMessages = [
  {
    version: '1.0',
    createSurface: {
      surfaceId: 'workspace-overview-1',
      catalogId: ERPNEXT_CATALOG_ID,
      sendDataModel: true,
      dataModel: {
        selected_supplier: 'Apex Electronics Ltd',
        wo_columns: [
          { fieldname: 'name', label: 'Work Order' },
          { fieldname: 'production_item', label: 'Item' },
          { fieldname: 'qty', label: 'Qty', fieldtype: 'Float' },
          { fieldname: 'status', label: 'Status' },
        ],
        wo_rows: [
          { name: 'MFG-WO-2026-0012', production_item: 'FG-Widget-A', qty: 50, status: 'In Process' },
          { name: 'MFG-WO-2026-0013', production_item: 'FG-Sensor-B', qty: 20, status: 'Completed' },
          { name: 'MFG-WO-2026-0014', production_item: 'FG-Chassis-C', qty: 15, status: 'Overdue' },
        ],
        kanban_cols: [
          { id: 'Not Started', title: 'Not Started' },
          { id: 'In Process', title: 'In Process' },
          { id: 'Completed', title: 'Completed' },
        ],
        kanban_cards: [
          { name: 'MFG-WO-2026-0015', title: 'FG-PowerPack', subtitle: 'Qty: 30 Nos', stage: 'Not Started', status: 'Draft' },
          { name: 'MFG-WO-2026-0012', title: 'FG-Widget-A', subtitle: 'Qty: 50 Nos', stage: 'In Process', status: 'In Process' },
          { name: 'MFG-WO-2026-0013', title: 'FG-Sensor-B', subtitle: 'Qty: 20 Nos', stage: 'Completed', status: 'Completed' },
        ],
        timeline_events: [
          {
            timestamp: '2026-11-28 09:15',
            actor: 'procurement@a2f.local',
            title: 'PO PUR-ORD-2026-0042 Submitted',
            detail: 'Approved for Apex Electronics Ltd (USD 4,200.00)',
            tone: 'success',
          },
          {
            timestamp: '2026-11-28 14:40',
            actor: 'shopfloor@a2f.local',
            title: 'Material Transferred to WIP',
            detail: '45 Nos RM-Aluminum-Plate moved to Work In Progress - A2F',
            tone: 'info',
          },
        ],
      },
      components: [
        {
          id: 'root',
          component: 'Column',
          catalogId: BASIC_CATALOG_ID,
          children: ['link_picker', 'wo_list', 'wo_kanban', 'wo_timeline'],
        },
        {
          id: 'link_picker',
          component: 'ErpField',
          doctype: 'Purchase Order',
          fieldname: 'supplier',
          fieldtype: 'Link',
          options: 'Supplier',
          label: 'Filter by Supplier (Live Link Search)',
          value: { '@path': '/selected_supplier' },
        },
        {
          id: 'wo_list',
          component: 'ErpRecordList',
          doctype: 'Work Order',
          title: 'Active Work Orders',
          columns: { '@path': '/wo_columns' },
          rows: { '@path': '/wo_rows' },
        },
        {
          id: 'wo_kanban',
          component: 'ErpKanban',
          doctype: 'Work Order',
          groupField: 'status',
          columns: { '@path': '/kanban_cols' },
          cards: { '@path': '/kanban_cards' },
        },
        {
          id: 'wo_timeline',
          component: 'ErpTimeline',
          title: 'Recent Operations',
          events: { '@path': '/timeline_events' },
        },
      ],
    },
  },
];

const MOCK_LINKS: Record<string, LinkOption[]> = {
  Supplier: [
    { value: 'Apex Electronics Ltd', label: 'SUP-0001 · Hardware & Metals' },
    { value: 'Apex Components Inc', label: 'SUP-0014 · Fasteners' },
    { value: 'Nordic Alloys AB', label: 'SUP-0029 · Raw Sheet' },
  ],
  Item: [
    { value: 'RM-Aluminum-Plate', label: '6061 Aluminum Sheet 2mm' },
    { value: 'RM-M3-Screw', label: 'M3x10 Stainless Screw' },
    { value: 'FG-Widget-A', label: 'Finished Widget Assembly A' },
  ],
};

export function createMockErpBridge(): ErpBridge {
  return {
    getCapabilities() {
      return {
        serverTools: true,
        message: true,
        updateModelContext: true,
        openLinks: false,
      };
    },
    async resolveLink({ doctype, txt = '' }) {
      const list = MOCK_LINKS[doctype] ?? MOCK_LINKS.Supplier;
      const q = txt.trim().toLowerCase();
      return q
        ? list.filter(
            (o) =>
              o.value.toLowerCase().includes(q) ||
              (o.label ?? '').toLowerCase().includes(q),
          )
        : list;
    },
    async commitAction({ token }): Promise<CommitActionResult> {
      const isMfg = token.includes('mfg');
      return {
        ok: true,
        doctype: isMfg ? 'Stock Entry' : 'Purchase Invoice',
        docname: isMfg ? 'MAT-STE-2026-0009' : 'ACC-PINV-2026-0018',
        docstatus: 0,
        message: isMfg
          ? 'Created Draft Stock Entry MAT-STE-2026-0009 (Manufacture)'
          : 'Created Draft Purchase Invoice ACC-PINV-2026-0018',
      };
    },
    async sendMessage(text: string) {
      console.info('[Playground sendMessage]', text);
    },
    async updateModelContext(text: string) {
      console.info('[Playground updateModelContext]', text);
    },
  };
}
