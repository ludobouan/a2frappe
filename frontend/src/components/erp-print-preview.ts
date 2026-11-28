import { css, html, nothing } from 'lit';
import { z } from 'zod';
import { DynamicStringSchema, DynamicValueSchema } from '@a2ui/web_core/v1_0';
import type { WebComponentImplementation } from '@a2ui/web_core/universal';
import { espressoBaseStyles } from '../styles/espresso-lit-styles.js';
import {
  ErpBaseElement,
  formatErpNumber,
  normalizeArrayProp,
  normalizeRecordProp,
} from './erp-base-element.js';

export const ErpPrintPreviewSchema = z.object({
  doctype: DynamicStringSchema,
  docname: DynamicStringSchema,
  status: DynamicStringSchema.optional(),
  header: DynamicValueSchema.optional(),
  lines: DynamicValueSchema.optional(),
  totals: DynamicValueSchema.optional(),
  currency: DynamicStringSchema.optional(),
});

export const ErpPrintPreviewApi = {
  name: 'ErpPrintPreview',
  schema: ErpPrintPreviewSchema,
};

export class ErpPrintPreviewElement extends ErpBaseElement<typeof ErpPrintPreviewApi> {
  protected override readonly api = ErpPrintPreviewApi;

  static override styles = [
    espressoBaseStyles,
    css`
      .voucher {
        background: var(--a2f-bg-primary, #ffffff);
        border: 1px solid var(--a2f-border-primary, #d4d4d1);
        border-radius: var(--a2f-radius-lg, 10px);
        overflow: hidden;
      }

      .voucher-top {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: 12px;
        padding: 14px 16px;
        background: var(--a2f-bg-secondary, #f8f8f7);
        border-bottom: 1px solid var(--a2f-border-secondary, #e5e5e2);
      }

      .doctype-label {
        font-size: 0.75rem;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: var(--a2f-text-secondary, #525252);
      }

      .docname {
        margin: 2px 0 0;
        font-size: 1rem;
        font-weight: 700;
      }

      .header-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
        gap: 10px 14px;
        padding: 14px 16px;
        border-bottom: 1px solid var(--a2f-border-secondary, #e5e5e2);
      }

      .meta-k {
        font-size: 0.75rem;
        color: var(--a2f-text-secondary, #525252);
      }

      .meta-v {
        font-weight: 500;
        margin-top: 2px;
      }

      .totals {
        display: flex;
        flex-direction: column;
        align-items: flex-end;
        gap: 4px;
        padding: 12px 16px;
        background: var(--a2f-bg-secondary, #f8f8f7);
        border-top: 1px solid var(--a2f-border-secondary, #e5e5e2);
      }

      .total-row {
        display: flex;
        justify-content: space-between;
        gap: 24px;
        min-width: 220px;
        font-size: 0.8125rem;
      }

      .total-row--bold {
        font-weight: 700;
        font-size: 0.9375rem;
        padding-top: 4px;
        border-top: 1px solid var(--a2f-border-primary, #d4d4d1);
      }
    `,
  ];

  private toKeyValuePairs(val: unknown): Array<{ label: string; value: unknown; bold?: boolean }> {
    if (Array.isArray(val)) {
      return val.map((item) => {
        const obj = normalizeRecordProp(item);
        return {
          label: String(obj.label ?? obj.key ?? ''),
          value: obj.value,
          bold: Boolean(obj.bold),
        };
      });
    }
    const rec = normalizeRecordProp(val);
    return Object.entries(rec).map(([k, v]) => ({ label: k, value: v }));
  }

  override render() {
    const props = this.resolvedProps;
    if (!props) return nothing;
    const headerEntries = this.toKeyValuePairs(props.header);
    const lines = normalizeArrayProp<Record<string, unknown>>(props.lines);
    const totalEntries = this.toKeyValuePairs(props.totals);
    const lineCols = lines.length > 0 ? Object.keys(lines[0]) : [];
    const currency = props.currency ? String(props.currency) : undefined;

    return html`
      <article class="voucher" aria-label=${`${props.doctype ?? 'Document'} ${props.docname ?? ''}`}>
        <div class="voucher-top">
          <div>
            <div class="doctype-label">${props.doctype ?? 'Voucher'}</div>
            <h3 class="docname a2f-mono">${props.docname ?? 'Draft Preview'}</h3>
          </div>
          ${props.status
            ? html`<span class="a2f-badge a2f-badge--info">${props.status}</span>`
            : nothing}
        </div>

        ${headerEntries.length > 0
          ? html`
              <div class="header-grid">
                ${headerEntries.map(
                  (entry) => html`
                    <div>
                      <div class="meta-k">${entry.label}</div>
                      <div class="meta-v">${String(entry.value ?? '—')}</div>
                    </div>
                  `,
                )}
              </div>
            `
          : nothing}

        ${lines.length > 0
          ? html`
              <div class="a2f-table-wrapper" style="border: none; border-radius: 0;" tabindex="0" role="region" aria-label="Line items">
                <table class="a2f-table">
                  <thead>
                    <tr>
                      ${lineCols.map((col) => html`<th scope="col">${col}</th>`)}
                    </tr>
                  </thead>
                  <tbody>
                    ${lines.map(
                      (row) => html`
                        <tr>
                          ${lineCols.map((col) => {
                            const val = row[col];
                            const isNum = typeof val === 'number';
                            const isMoney = isNum && /rate|amount|total|price/i.test(col) && currency;
                            return html`<td class=${isNum ? 'a2f-num' : ''}>
                              ${isMoney
                                ? formatErpNumber(val, { currency })
                                : isNum
                                  ? formatErpNumber(val)
                                  : String(val ?? '—')}
                            </td>`;
                          })}
                        </tr>
                      `,
                    )}
                  </tbody>
                </table>
              </div>
            `
          : nothing}

        ${totalEntries.length > 0
          ? html`
              <div class="totals">
                ${totalEntries.map(
                  (entry, idx) => html`
                    <div class="total-row ${entry.bold || idx === totalEntries.length - 1 ? 'total-row--bold' : ''}">
                      <span>${entry.label}</span>
                      <span class="a2f-num">
                        ${typeof entry.value === 'number'
                          ? formatErpNumber(entry.value, { currency })
                          : String(entry.value ?? '')}
                      </span>
                    </div>
                  `,
                )}
              </div>
            `
          : nothing}
      </article>
    `;
  }
}

export const ErpPrintPreviewImpl: WebComponentImplementation<typeof ErpPrintPreviewSchema> = {
  ...ErpPrintPreviewApi,
  tagName: 'a2f-erp-print-preview',
  element: ErpPrintPreviewElement,
};
