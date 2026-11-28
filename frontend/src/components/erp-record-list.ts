import { css, html, nothing } from 'lit';
import { state } from 'lit/decorators.js';
import { z } from 'zod';
import {
  ActionSchema,
  DynamicBooleanSchema,
  DynamicStringSchema,
  DynamicValueSchema,
} from '@a2ui/web_core/v1_0';
import type { WebComponentImplementation } from '@a2ui/web_core/universal';
import { espressoBaseStyles } from '../styles/espresso-lit-styles.js';
import { ErpBaseElement, formatErpNumber, normalizeArrayProp } from './erp-base-element.js';

export interface RecordListColumn {
  fieldname: string;
  label: string;
  fieldtype?: string;
  sortable?: boolean;
  currency?: string;
}

export const ErpRecordListSchema = z.object({
  doctype: z.string(),
  title: DynamicStringSchema.optional(),
  columns: DynamicValueSchema,
  rows: DynamicValueSchema,
  onSelectAction: z.union([z.string(), ActionSchema]).optional(),
  emptyText: DynamicStringSchema.optional(),
  searchable: DynamicBooleanSchema.optional(),
});

export const ErpRecordListApi = {
  name: 'ErpRecordList',
  schema: ErpRecordListSchema,
};

const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });

export class ErpRecordListElement extends ErpBaseElement<typeof ErpRecordListApi> {
  protected override readonly api = ErpRecordListApi;

  @state() private query = '';
  @state() private sortField = '';
  @state() private sortDirection: 'ascending' | 'descending' = 'ascending';
  @state() private liveStatus = '';

  static override styles = [
    espressoBaseStyles,
    css`
      .list-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 10px;
        padding: 10px 12px;
        background: var(--a2f-bg-secondary, #f8f8f7);
        border-bottom: 1px solid var(--a2f-border-secondary, #e5e5e2);
      }

      .search-input {
        width: 220px;
        max-width: 100%;
        min-height: 30px;
        padding: 4px 10px;
      }

      .sort-btn {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
        width: 100%;
        min-height: 28px;
        padding: 8px 10px;
        border: none;
        background: transparent;
        color: inherit;
        font: inherit;
        font-weight: 600;
        cursor: pointer;
        text-align: start;
      }

      .sort-btn:hover {
        background: var(--a2f-bg-tertiary, #f1f0ee);
      }

      .row-btn {
        border: none;
        background: transparent;
        color: var(--a2f-text-info, #1d4ed8);
        font: inherit;
        font-weight: 600;
        cursor: pointer;
        padding: 2px 0;
        text-align: start;
      }

      .row-btn:hover {
        text-decoration: underline;
      }

      .empty-row {
        padding: 20px;
        text-align: center;
        color: var(--a2f-text-secondary, #525252);
      }
    `,
  ];

  private statusVariant(val: string): 'success' | 'warning' | 'danger' | 'info' {
    const v = val.toLowerCase();
    if (/complete|paid|submitted|approved|matched|in stock|active/.test(v)) return 'success';
    if (/draft|pending|in process|open|partial/.test(v)) return 'warning';
    if (/cancel|overdue|shortage|unmatched|error|rejected/.test(v)) return 'danger';
    return 'info';
  }

  private toggleSort(col: RecordListColumn, rowCount: number): void {
    const nextDir: 'ascending' | 'descending' =
      this.sortField === col.fieldname && this.sortDirection === 'ascending'
        ? 'descending'
        : 'ascending';
    this.sortField = col.fieldname;
    this.sortDirection = nextDir;
    this.liveStatus = `Sorted by ${col.label}, ${nextDir}, ${rowCount} rows`;
  }

  private selectRow(row: Record<string, unknown>): void {
    const props = this.resolvedProps;
    if (typeof props?.onSelectAction === 'function') {
      void (props.onSelectAction as () => Promise<void>)();
      return;
    }
    const actionName =
      typeof props?.onSelectAction === 'string' && props.onSelectAction
        ? props.onSelectAction
        : 'select_record';
    void this.dispatchErpAction(actionName, {
      doctype: props?.doctype,
      name: row.name,
      row,
    });
  }

  override render() {
    const props = this.resolvedProps;
    if (!props) return nothing;

    const columns = normalizeArrayProp<RecordListColumn>(props.columns);
    const rawRows = normalizeArrayProp<Record<string, unknown>>(props.rows);
    const searchable = props.searchable !== false;
    const title = props.title ? String(props.title) : `${props.doctype} List`;

    const q = this.query.trim().toLowerCase();
    const filtered = q
      ? rawRows.filter((r) =>
          columns.some((c) => String(r[c.fieldname] ?? '').toLowerCase().includes(q)),
        )
      : rawRows;

    const sorted = [...filtered];
    if (this.sortField) {
      const col = columns.find((c) => c.fieldname === this.sortField);
      const isNum =
        col?.fieldtype === 'Currency' || col?.fieldtype === 'Float' || col?.fieldtype === 'Int';
      const factor = this.sortDirection === 'ascending' ? 1 : -1;
      sorted.sort((a, b) => {
        const av = a[this.sortField];
        const bv = b[this.sortField];
        if (isNum) {
          return factor * ((Number(av) || 0) - (Number(bv) || 0));
        }
        return factor * collator.compare(String(av ?? ''), String(bv ?? ''));
      });
    }

    return html`
      <div class="a2f-table-wrapper" role="region" aria-label=${title} tabindex="0">
        <div class="list-header">
          <div>
            <span class="a2f-heading">${title}</span>
            <span class="a2f-muted" style="margin-inline-start: 8px;">(${sorted.length})</span>
          </div>
          ${searchable
            ? html`<search>
                <input
                  type="search"
                  class="a2f-input search-input"
                  aria-label=${`Filter ${props.doctype}`}
                  placeholder="Filter records…"
                  .value=${this.query}
                  @input=${(e: Event) => {
                    this.query = (e.target as HTMLInputElement).value;
                  }}
                />
              </search>`
            : nothing}
        </div>
        <div class="a2f-visually-hidden" role="status">${this.liveStatus}</div>
        <table class="a2f-table">
          <thead>
            <tr>
              ${columns.map((col) => {
                const sortable = col.sortable !== false;
                const isSorted = this.sortField === col.fieldname;
                if (!sortable) {
                  return html`<th scope="col">${col.label}</th>`;
                }
                return html`
                  <th
                    scope="col"
                    aria-sort=${isSorted ? this.sortDirection : nothing}
                  >
                    <button
                      type="button"
                      class="sort-btn"
                      @click=${() => this.toggleSort(col, sorted.length)}
                    >
                      <span>${col.label}</span>
                      <span aria-hidden="true">
                        ${isSorted ? (this.sortDirection === 'ascending' ? '↑' : '↓') : '↕'}
                      </span>
                    </button>
                  </th>
                `;
              })}
            </tr>
          </thead>
          <tbody>
            ${sorted.length === 0
              ? html`<tr>
                  <td colspan=${Math.max(1, columns.length)} class="empty-row">
                    ${props.emptyText ?? `No ${props.doctype} records found.`}
                  </td>
                </tr>`
              : sorted.map(
                  (row) => html`
                    <tr>
                      ${columns.map((col, idx) => {
                        const val = row[col.fieldname];
                        if (idx === 0) {
                          return html`<th scope="row">
                            <button type="button" class="row-btn a2f-mono" @click=${() => this.selectRow(row)}>
                              ${String(val ?? row.name ?? '—')}
                            </button>
                          </th>`;
                        }
                        if (col.fieldname === 'status' || col.fieldname === 'workflow_state') {
                          const s = String(val ?? 'Unknown');
                          return html`<td>
                            <span class="a2f-badge a2f-badge--${this.statusVariant(s)}">${s}</span>
                          </td>`;
                        }
                        const isNum =
                          col.fieldtype === 'Currency' ||
                          col.fieldtype === 'Float' ||
                          col.fieldtype === 'Int';
                        return html`<td class=${isNum ? 'a2f-num' : ''}>
                          ${isNum
                            ? formatErpNumber(val, { currency: col.currency })
                            : String(val ?? '—')}
                        </td>`;
                      })}
                    </tr>
                  `,
                )}
          </tbody>
        </table>
      </div>
    `;
  }
}

export const ErpRecordListImpl: WebComponentImplementation<typeof ErpRecordListSchema> = {
  ...ErpRecordListApi,
  tagName: 'a2f-erp-record-list',
  element: ErpRecordListElement,
};
