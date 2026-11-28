import { css, html, nothing } from 'lit';
import { state } from 'lit/decorators.js';
import { z } from 'zod';
import {
  DynamicBooleanSchema,
  DynamicNumberSchema,
  DynamicStringSchema,
  DynamicValueSchema,
} from '@a2ui/web_core/v1_0';
import type { WebComponentImplementation } from '@a2ui/web_core/universal';
import { recordSurfaceOverride, type LinkOption } from '../catalog/erp-bridge.js';
import { espressoBaseStyles } from '../styles/espresso-lit-styles.js';
import { ErpBaseElement, normalizeArrayProp } from './erp-base-element.js';

export interface MatchCandidate {
  value: string;
  label?: string;
  score?: number;
}

export const ErpMatchRowSchema = z.object({
  fieldname: z.string().optional(),
  sourceLabel: DynamicStringSchema,
  sourceValue: DynamicStringSchema,
  matchedDoctype: z.string(),
  matchedValue: DynamicStringSchema.optional(),
  matchedLabel: DynamicStringSchema.optional(),
  confidence: DynamicNumberSchema.optional(),
  status: DynamicStringSchema.optional(),
  candidates: DynamicValueSchema.optional(),
  readOnly: DynamicBooleanSchema.optional(),
});

export const ErpMatchRowApi = {
  name: 'ErpMatchRow',
  schema: ErpMatchRowSchema,
};

export class ErpMatchRowElement extends ErpBaseElement<typeof ErpMatchRowApi> {
  protected override readonly api = ErpMatchRowApi;

  @state() private searching = false;
  @state() private searchText = '';
  @state() private searchResults: LinkOption[] = [];

  static override styles = [
    espressoBaseStyles,
    css`
      .match-row {
        display: grid;
        grid-template-columns: minmax(0, 1fr) auto minmax(0, 1.2fr);
        gap: 12px;
        align-items: center;
      }

      @media (max-width: 560px) {
        .match-row {
          grid-template-columns: 1fr;
        }
      }

      .side-label {
        font-size: 0.75rem;
        color: var(--a2f-text-secondary, #525252);
        margin-bottom: 2px;
      }

      .source-val {
        font-weight: 600;
        word-break: break-word;
      }

      .arrow-col {
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 4px;
      }

      .picker-row {
        display: flex;
        gap: 6px;
        align-items: center;
      }

      .search-panel {
        margin-top: 8px;
        display: flex;
        flex-direction: column;
        gap: 6px;
      }

      .search-list {
        list-style: none;
        margin: 0;
        padding: 4px;
        border: 1px solid var(--a2f-border-primary, #d4d4d1);
        border-radius: var(--a2f-radius-sm, 6px);
        background: var(--a2f-bg-primary, #ffffff);
        max-height: 150px;
        overflow-y: auto;
      }

      .search-item {
        width: 100%;
        text-align: start;
        padding: 5px 8px;
        border: none;
        background: transparent;
        color: inherit;
        font: inherit;
        font-size: 0.8125rem;
        border-radius: 4px;
        cursor: pointer;
      }

      .search-item:hover {
        background: var(--a2f-bg-tertiary, #f1f0ee);
      }
    `,
  ];

  private confidencePct(raw: unknown): number | null {
    if (typeof raw !== 'number' || Number.isNaN(raw)) return null;
    return raw <= 1 ? Math.round(raw * 100) : Math.round(raw);
  }

  private applyMatch(nextValue: string): void {
    const props = this.resolvedProps as Record<string, unknown> | undefined;
    const setter = props?.setMatchedValue as ((v: string) => void) | undefined;
    setter?.(nextValue);
    if (typeof props?.fieldname === 'string' && props.fieldname) {
      recordSurfaceOverride(this.surfaceId, props.fieldname, nextValue);
    }
    this.searching = false;
    void this.dispatchErpAction('erp_match_override', {
      fieldname: props?.fieldname,
      matchedDoctype: props?.matchedDoctype,
      sourceValue: props?.sourceValue,
      matchedValue: nextValue,
    });
  }

  private async runSearch(txt: string): Promise<void> {
    const props = this.resolvedProps;
    if (!props?.matchedDoctype || !this.bridge) {
      this.searchResults = [];
      return;
    }
    this.searchResults = await this.bridge.resolveLink({
      doctype: props.matchedDoctype,
      txt,
      limit: 10,
    });
  }

  override render() {
    const props = this.resolvedProps;
    if (!props) return nothing;
    const pct = this.confidencePct(props.confidence);
    const candidates = normalizeArrayProp<MatchCandidate>(props.candidates);
    const currentMatch = String(props.matchedValue ?? '');
    const readOnly = Boolean(props.readOnly);

    const badgeVariant =
      pct === null
        ? 'info'
        : pct >= 85
          ? 'success'
          : pct >= 60
            ? 'warning'
            : 'danger';

    const options = [...candidates];
    if (currentMatch && !options.some((c) => c.value === currentMatch)) {
      options.unshift({
        value: currentMatch,
        label: props.matchedLabel ? String(props.matchedLabel) : currentMatch,
      });
    }

    return html`
      <div class="a2f-card-subtle">
        <div class="match-row">
          <div>
            <div class="side-label">${props.sourceLabel}</div>
            <div class="source-val">${props.sourceValue}</div>
          </div>

          <div class="arrow-col">
            <span aria-hidden="true">→</span>
            ${pct !== null
              ? html`<span class="a2f-badge a2f-badge--${badgeVariant} a2f-num">${pct}% match</span>`
              : nothing}
          </div>

          <div>
            <div class="side-label">${props.matchedDoctype}</div>
            <div class="picker-row">
              ${readOnly
                ? html`<div class="a2f-mono" style="font-weight:600;">${currentMatch || 'Unmatched'}</div>`
                : html`
                    <select
                      class="a2f-select"
                      aria-label=${`Matched ${props.matchedDoctype} for ${props.sourceLabel}`}
                      .value=${currentMatch}
                      @change=${(e: Event) =>
                        this.applyMatch((e.target as HTMLSelectElement).value)}
                    >
                      <option value="">Select ${props.matchedDoctype}…</option>
                      ${options.map(
                        (opt) => html`
                          <option value=${opt.value} ?selected=${opt.value === currentMatch}>
                            ${opt.label && opt.label !== opt.value
                              ? `${opt.value} — ${opt.label}`
                              : opt.value}
                          </option>
                        `,
                      )}
                    </select>
                    ${this.bridge
                      ? html`<button
                          type="button"
                          class="a2f-btn"
                          aria-expanded=${this.searching ? 'true' : 'false'}
                          @click=${() => {
                            this.searching = !this.searching;
                            if (this.searching) {
                              this.searchText = '';
                              void this.runSearch('');
                            }
                          }}
                        >
                          Search
                        </button>`
                      : nothing}
                  `}
            </div>
          </div>
        </div>

        ${this.searching
          ? html`
              <div class="search-panel">
                <input
                  type="search"
                  class="a2f-input"
                  aria-label=${`Search ${props.matchedDoctype}`}
                  placeholder="Type to search ERPNext records…"
                  .value=${this.searchText}
                  @input=${(e: Event) => {
                    const txt = (e.target as HTMLInputElement).value;
                    this.searchText = txt;
                    void this.runSearch(txt);
                  }}
                />
                <ul class="search-list" role="listbox">
                  ${this.searchResults.length === 0
                    ? html`<li class="a2f-muted" style="padding:6px;">No matches</li>`
                    : this.searchResults.map(
                        (item) => html`
                          <li>
                            <button
                              type="button"
                              class="search-item"
                              @click=${() => this.applyMatch(item.value)}
                            >
                              <strong>${item.value}</strong>
                              ${item.label && item.label !== item.value
                                ? html` <span class="a2f-muted">— ${item.label}</span>`
                                : nothing}
                            </button>
                          </li>
                        `,
                      )}
                </ul>
              </div>
            `
          : nothing}
      </div>
    `;
  }
}

export const ErpMatchRowImpl: WebComponentImplementation<typeof ErpMatchRowSchema> = {
  ...ErpMatchRowApi,
  tagName: 'a2f-erp-match-row',
  element: ErpMatchRowElement,
};
