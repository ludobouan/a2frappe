import { css, html, nothing } from 'lit';
import { z } from 'zod';
import {
  DynamicBooleanSchema,
  DynamicStringSchema,
  DynamicValueSchema,
} from '@a2ui/web_core/v1_0';
import type { WebComponentImplementation } from '@a2ui/web_core/universal';
import { recordSurfaceOverride } from '../catalog/erp-bridge.js';
import { espressoBaseStyles } from '../styles/espresso-lit-styles.js';
import { ErpBaseElement, formatErpNumber, normalizeArrayProp } from './erp-base-element.js';

export interface ChildTableColumn {
  fieldname: string;
  label: string;
  fieldtype?: string;
  align?: 'left' | 'right';
  readOnly?: boolean;
  currency?: string;
}

export const ErpChildTableSchema = z.object({
  parentDoctype: z.string().optional(),
  childDoctype: z.string().optional(),
  fieldname: z.string(),
  title: DynamicStringSchema.optional(),
  columns: DynamicValueSchema,
  rows: DynamicValueSchema,
  readOnly: DynamicBooleanSchema.optional(),
  showTotals: DynamicBooleanSchema.optional(),
});

export const ErpChildTableApi = {
  name: 'ErpChildTable',
  schema: ErpChildTableSchema,
};

export class ErpChildTableElement extends ErpBaseElement<typeof ErpChildTableApi> {
  protected override readonly api = ErpChildTableApi;

  static override styles = [
    espressoBaseStyles,
    css`
      .toolbar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        padding: 10px 12px;
        background: var(--a2f-bg-secondary, #f8f8f7);
        border-bottom: 1px solid var(--a2f-border-secondary, #e5e5e2);
      }

      .cell-input {
        width: 100%;
        min-width: 72px;
        padding: 4px 6px;
        min-height: 28px;
        border-radius: 4px;
        border: 1px solid var(--a2f-border-primary, #d4d4d1);
        background: var(--a2f-bg-primary, #ffffff);
        color: var(--a2f-text-primary, #171717);
        font: inherit;
        font-size: 0.8125rem;
      }

      .align-right {
        text-align: end;
      }

      tfoot td,
      tfoot th {
        font-weight: 650;
        background: var(--a2f-bg-secondary, #f8f8f7);
        border-top: 1px solid var(--a2f-border-primary, #d4d4d1);
      }

      .row-del {
        min-height: 26px;
        padding: 2px 8px;
      }
    `,
  ];

  private isNumericCol(col: ChildTableColumn): boolean {
    return col.fieldtype === 'Float' || col.fieldtype === 'Int' || col.fieldtype === 'Currency';
  }

  private updateRows(nextRows: Array<Record<string, unknown>>): void {
    const props = this.resolvedProps as Record<string, unknown> | undefined;
    const setter = props?.setRows as ((val: unknown) => void) | undefined;
    setter?.(nextRows);
    if (typeof props?.fieldname === 'string' && props.fieldname) {
      recordSurfaceOverride(this.surfaceId, props.fieldname, nextRows);
    }
    void this.dispatchErpAction('erp_child_table_change', {
      parentDoctype: props?.parentDoctype,
      childDoctype: props?.childDoctype,
      fieldname: props?.fieldname,
      rows: nextRows,
    });
  }

  private handleCellInput(
    rows: Array<Record<string, unknown>>,
    rowIdx: number,
    col: ChildTableColumn,
    rawValue: string,
  ): void {
    const isNum = this.isNumericCol(col);
    const parsed = isNum ? (rawValue === '' ? 0 : Number(rawValue)) : rawValue;
    const nextRows = rows.map((row, idx) =>
      idx === rowIdx ? { ...row, [col.fieldname]: parsed } : row,
    );
    this.updateRows(nextRows);
  }

  private addRow(rows: Array<Record<string, unknown>>, columns: ChildTableColumn[]): void {
    const emptyRow: Record<string, unknown> = {};
    for (const col of columns) {
      emptyRow[col.fieldname] = this.isNumericCol(col) ? 0 : '';
    }
    this.updateRows([...rows, emptyRow]);
  }

  private removeRow(rows: Array<Record<string, unknown>>, rowIdx: number): void {
    this.updateRows(rows.filter((_, idx) => idx !== rowIdx));
  }

  override render() {
    const props = this.resolvedProps;
    if (!props) return nothing;
    const columns = normalizeArrayProp<ChildTableColumn>(props.columns);
    const rows = normalizeArrayProp<Record<string, unknown>>(props.rows);
    const readOnly = Boolean(props.readOnly);
    const showTotals = props.showTotals !== false;
    const title = props.title ? String(props.title) : props.fieldname;
    const hasNumericCol = columns.some((c) => this.isNumericCol(c));

    return html`
      <div class="a2f-table-wrapper" role="region" aria-label=${title} tabindex="0">
        <div class="toolbar">
          <div>
            <span class="a2f-heading">${title}</span>
            <span class="a2f-muted" style="margin-inline-start: 8px;">(${rows.length} rows)</span>
          </div>
          ${!readOnly
            ? html`<button
                type="button"
                class="a2f-btn"
                @click=${() => this.addRow(rows, columns)}
              >
                + Add Row
              </button>`
            : nothing}
        </div>
        <table class="a2f-table">
          <thead>
            <tr>
              <th scope="col">#</th>
              ${columns.map(
                (col) =>
                  html`<th scope="col" class=${col.align === 'right' || this.isNumericCol(col) ? 'align-right' : ''}>
                    ${col.label}
                  </th>`,
              )}
              ${!readOnly ? html`<th scope="col"><span class="a2f-visually-hidden">Actions</span></th>` : nothing}
            </tr>
          </thead>
          <tbody>
            ${rows.length === 0
              ? html`<tr>
                  <td colspan=${columns.length + (readOnly ? 1 : 2)} class="a2f-muted">No child rows</td>
                </tr>`
              : rows.map(
                  (row, rIdx) => html`
                    <tr>
                      <th scope="row" class="a2f-num">${rIdx + 1}</th>
                      ${columns.map((col) => {
                        const val = row[col.fieldname];
                        const isNum = this.isNumericCol(col);
                        const colReadOnly = readOnly || Boolean(col.readOnly);
                        const alignClass = col.align === 'right' || isNum ? 'align-right a2f-num' : '';
                        if (colReadOnly) {
                          return html`<td class=${alignClass}>
                            ${isNum
                              ? formatErpNumber(val, { currency: col.currency })
                              : String(val ?? '')}
                          </td>`;
                        }
                        return html`<td class=${alignClass}>
                          <input
                            class="cell-input ${isNum ? 'align-right a2f-num' : ''}"
                            type=${isNum ? 'number' : 'text'}
                            step=${col.fieldtype === 'Int' ? '1' : isNum ? 'any' : nothing}
                            aria-label=${`${col.label} row ${rIdx + 1}`}
                            .value=${val == null ? '' : String(val)}
                            @input=${(e: Event) =>
                              this.handleCellInput(
                                rows,
                                rIdx,
                                col,
                                (e.target as HTMLInputElement).value,
                              )}
                          />
                        </td>`;
                      })}
                      ${!readOnly
                        ? html`<td>
                            <button
                              type="button"
                              class="a2f-btn a2f-btn--ghost row-del"
                              aria-label=${`Remove row ${rIdx + 1}`}
                              @click=${() => this.removeRow(rows, rIdx)}
                            >
                              ×
                            </button>
                          </td>`
                        : nothing}
                    </tr>
                  `,
                )}
          </tbody>
          ${showTotals && hasNumericCol && rows.length > 0
            ? html`
                <tfoot>
                  <tr>
                    <th scope="row">Total</th>
                    ${columns.map((col) => {
                      if (!this.isNumericCol(col)) {
                        return html`<td></td>`;
                      }
                      const sum = rows.reduce((acc, r) => acc + (Number(r[col.fieldname]) || 0), 0);
                      return html`<td class="align-right a2f-num">
                        ${formatErpNumber(sum, { currency: col.currency })}
                      </td>`;
                    })}
                    ${!readOnly ? html`<td></td>` : nothing}
                  </tr>
                </tfoot>
              `
            : nothing}
        </table>
      </div>
    `;
  }
}

export const ErpChildTableImpl: WebComponentImplementation<typeof ErpChildTableSchema> = {
  ...ErpChildTableApi,
  tagName: 'a2f-erp-child-table',
  element: ErpChildTableElement,
};
