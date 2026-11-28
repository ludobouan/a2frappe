import { css, html, nothing } from 'lit';
import { z } from 'zod';
import { DynamicStringSchema, DynamicValueSchema } from '@a2ui/web_core/v1_0';
import type { WebComponentImplementation } from '@a2ui/web_core/universal';
import { espressoBaseStyles } from '../styles/espresso-lit-styles.js';
import { ErpBaseElement, normalizeArrayProp } from './erp-base-element.js';

export interface DiffEntry {
  field: string;
  label?: string;
  before: unknown;
  after: unknown;
  severity?: 'info' | 'warning' | 'danger' | 'success';
}

export const ErpDiffViewSchema = z.object({
  title: DynamicStringSchema.optional(),
  diffs: DynamicValueSchema,
});

export const ErpDiffViewApi = {
  name: 'ErpDiffView',
  schema: ErpDiffViewSchema,
};

export class ErpDiffViewElement extends ErpBaseElement<typeof ErpDiffViewApi> {
  protected override readonly api = ErpDiffViewApi;

  static override styles = [
    espressoBaseStyles,
    css`
      .diff-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 10px 12px;
        border-bottom: 1px solid var(--a2f-border-secondary, #e5e5e2);
        background: var(--a2f-bg-secondary, #f8f8f7);
      }

      .cell-before {
        color: var(--a2f-text-danger, #b91c1c);
        background: var(--a2f-bg-danger, #fef2f2);
        font-family: var(--a2f-font-mono, monospace);
      }

      .cell-after {
        color: var(--a2f-text-success, #15803d);
        background: var(--a2f-bg-success, #ecfdf3);
        font-family: var(--a2f-font-mono, monospace);
      }

      .empty {
        padding: 16px;
        text-align: center;
        color: var(--a2f-text-secondary, #525252);
      }
    `,
  ];

  private formatCell(val: unknown): string {
    if (val === null || val === undefined || val === '') return '—';
    if (typeof val === 'object') return JSON.stringify(val);
    return String(val);
  }

  override render() {
    const props = this.resolvedProps;
    if (!props) return nothing;
    const diffs = normalizeArrayProp<DiffEntry>(props.diffs);
    const title = props.title ? String(props.title) : 'Proposed Changes';

    return html`
      <div class="a2f-table-wrapper" role="region" aria-label=${title} tabindex="0">
        <div class="diff-header">
          <h3 class="a2f-heading">${title}</h3>
          <span class="a2f-badge a2f-num">${diffs.length} ${diffs.length === 1 ? 'change' : 'changes'}</span>
        </div>
        ${diffs.length === 0
          ? html`<div class="empty">No field differences detected.</div>`
          : html`
              <table class="a2f-table">
                <thead>
                  <tr>
                    <th scope="col">Field</th>
                    <th scope="col">Before (ERP)</th>
                    <th scope="col">After (Proposed)</th>
                    <th scope="col">Impact</th>
                  </tr>
                </thead>
                <tbody>
                  ${diffs.map((diff) => {
                    const sev = diff.severity ?? 'info';
                    return html`
                      <tr>
                        <th scope="row">${diff.label || diff.field}</th>
                        <td class="cell-before a2f-num"><span aria-hidden="true">− </span>${this.formatCell(diff.before)}</td>
                        <td class="cell-after a2f-num"><span aria-hidden="true">+ </span>${this.formatCell(diff.after)}</td>
                        <td>
                          <span class="a2f-badge a2f-badge--${sev}">${sev}</span>
                        </td>
                      </tr>
                    `;
                  })}
                </tbody>
              </table>
            `}
      </div>
    `;
  }
}

export const ErpDiffViewImpl: WebComponentImplementation<typeof ErpDiffViewSchema> = {
  ...ErpDiffViewApi,
  tagName: 'a2f-erp-diff-view',
  element: ErpDiffViewElement,
};
