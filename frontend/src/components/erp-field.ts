import { css, html, nothing } from 'lit';
import { state } from 'lit/decorators.js';
import { z } from 'zod';
import {
  DynamicBooleanSchema,
  DynamicStringSchema,
  DynamicValueSchema,
} from '@a2ui/web_core/v1_0';
import type { WebComponentImplementation } from '@a2ui/web_core/universal';
import { recordSurfaceOverride, type LinkOption } from '../catalog/erp-bridge.js';
import { espressoBaseStyles } from '../styles/espresso-lit-styles.js';
import { ErpBaseElement, formatErpNumber, normalizeRecordProp } from './erp-base-element.js';

export const ErpFieldSchema = z.object({
  doctype: z.string().optional(),
  fieldname: z.string(),
  fieldtype: z.string().default('Data'),
  label: DynamicStringSchema,
  value: DynamicValueSchema.optional(),
  options: DynamicValueSchema.optional(),
  currency: DynamicStringSchema.optional(),
  placeholder: DynamicStringSchema.optional(),
  readOnly: DynamicBooleanSchema.optional(),
  required: DynamicBooleanSchema.optional(),
  description: DynamicStringSchema.optional(),
  filters: DynamicValueSchema.optional(),
});

export const ErpFieldApi = {
  name: 'ErpField',
  schema: ErpFieldSchema,
};

let fieldSeq = 0;

export class ErpFieldElement extends ErpBaseElement<typeof ErpFieldApi> {
  protected override readonly api = ErpFieldApi;

  private readonly uid = `a2f-field-${++fieldSeq}`;
  @state() private linkOpen = false;
  @state() private linkLoading = false;
  @state() private linkOptions: LinkOption[] = [];
  @state() private linkQuery = '';
  @state() private activeIndex = -1;
  @state() private touched = false;
  @state() private errorMessage = '';
  private debounceTimer: ReturnType<typeof setTimeout> | undefined;

  static override styles = [
    espressoBaseStyles,
    css`
      .field-group {
        display: flex;
        flex-direction: column;
        gap: 4px;
        position: relative;
      }

      .label-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
      }

      label {
        font-size: 0.75rem;
        font-weight: 600;
        color: var(--a2f-text-secondary, #525252);
      }

      .req-star {
        color: var(--a2f-text-danger, #b91c1c);
        margin-inline-start: 2px;
      }

      .hint {
        font-size: 0.75rem;
        color: var(--a2f-text-tertiary, #6b6b6b);
      }

      .error-msg {
        font-size: 0.75rem;
        color: var(--a2f-text-danger, #b91c1c);
        display: flex;
        align-items: center;
        gap: 4px;
      }

      .a2f-input:user-invalid,
      .a2f-input[aria-invalid="true"],
      .a2f-select[aria-invalid="true"],
      .a2f-textarea[aria-invalid="true"] {
        border-color: var(--a2f-border-danger, #fca5a5);
        background: var(--a2f-bg-danger, #fef2f2);
      }

      .check-wrap {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        min-height: 34px;
        cursor: pointer;
      }

      .check-wrap input[type="checkbox"] {
        width: 16px;
        height: 16px;
        margin: 0;
      }

      .link-box {
        position: relative;
      }

      .link-dropdown {
        position: absolute;
        inset-inline: 0;
        top: calc(100% + 4px);
        z-index: 20;
        max-height: 200px;
        overflow-y: auto;
        margin: 0;
        padding: 4px;
        list-style: none;
        background: var(--a2f-bg-primary, #ffffff);
        border: 1px solid var(--a2f-border-primary, #d4d4d1);
        border-radius: var(--a2f-radius-md, 8px);
        box-shadow: 0 8px 20px rgba(0, 0, 0, 0.12);
      }

      .link-option {
        display: flex;
        flex-direction: column;
        padding: 6px 8px;
        border-radius: var(--a2f-radius-sm, 6px);
        cursor: pointer;
        font-size: 0.8125rem;
      }

      .link-option[aria-selected="true"],
      .link-option:hover {
        background: var(--a2f-bg-tertiary, #f1f0ee);
      }

      .link-option-sub {
        font-size: 0.75rem;
        color: var(--a2f-text-secondary, #525252);
      }

      .readonly-box {
        min-height: 34px;
        padding: 6px 10px;
        border-radius: var(--a2f-radius-sm, 6px);
        border: 1px solid var(--a2f-border-secondary, #e5e5e2);
        background: var(--a2f-bg-secondary, #f8f8f7);
        display: flex;
        align-items: center;
      }
    `,
  ];

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    if (this.debounceTimer) {
      clearTimeout(this.debounceTimer);
      this.debounceTimer = undefined;
    }
  }

  private parseSelectOptions(raw: unknown): Array<{ value: string; label: string }> {
    if (typeof raw === 'string') {
      return raw
        .split('\n')
        .map((s) => s.trim())
        .filter(Boolean)
        .map((s) => ({ value: s, label: s }));
    }
    if (Array.isArray(raw)) {
      return raw.map((item) => {
        if (item && typeof item === 'object') {
          const obj = item as Record<string, unknown>;
          const v = String(obj.value ?? obj.label ?? '');
          return { value: v, label: String(obj.label ?? v) };
        }
        const s = String(item);
        return { value: s, label: s };
      });
    }
    return [];
  }

  private commitValue(next: unknown): void {
    const props = this.resolvedProps as Record<string, unknown> | undefined;
    const setter = props?.setValue as ((val: unknown) => void) | undefined;
    setter?.(next);
    if (typeof props?.fieldname === 'string' && props.fieldname) {
      recordSurfaceOverride(this.surfaceId, props.fieldname, next);
    }
    if (this.touched) {
      this.validateValue(next);
    }
    void this.dispatchErpAction('erp_field_change', {
      doctype: props?.doctype,
      fieldname: props?.fieldname,
      value: next,
    });
  }

  private validateValue(val: unknown): void {
    const props = this.resolvedProps;
    if (props?.required && (val === '' || val === null || val === undefined)) {
      this.errorMessage = `${props.label ?? props.fieldname ?? 'Field'} is required.`;
    } else {
      this.errorMessage = '';
    }
  }

  private async runLinkSearch(txt: string): Promise<void> {
    const props = this.resolvedProps;
    const targetDoctype =
      (typeof props?.options === 'string' && props.options) || props?.doctype || '';
    if (!targetDoctype || !this.bridge) {
      this.linkOptions = [];
      return;
    }
    this.linkLoading = true;
    try {
      const filters = props?.filters ? normalizeRecordProp(props.filters) : undefined;
      this.linkOptions = await this.bridge.resolveLink({
        doctype: targetDoctype,
        txt,
        filters,
        limit: 15,
      });
      this.linkOpen = true;
      this.activeIndex = this.linkOptions.length > 0 ? 0 : -1;
    } catch {
      this.linkOptions = [];
    } finally {
      this.linkLoading = false;
    }
  }

  private scheduleLinkSearch(txt: string): void {
    if (this.debounceTimer) clearTimeout(this.debounceTimer);
    this.debounceTimer = setTimeout(() => {
      void this.runLinkSearch(txt);
    }, 120);
  }

  private selectLinkOption(opt: LinkOption): void {
    this.linkQuery = opt.value;
    this.linkOpen = false;
    this.touched = true;
    this.commitValue(opt.value);
  }

  private handleLinkKeydown(e: KeyboardEvent): void {
    if (!this.linkOpen || this.linkOptions.length === 0) {
      if (e.key === 'ArrowDown') {
        void this.runLinkSearch(this.linkQuery);
      }
      return;
    }
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      this.activeIndex = (this.activeIndex + 1) % this.linkOptions.length;
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      this.activeIndex = (this.activeIndex - 1 + this.linkOptions.length) % this.linkOptions.length;
    } else if (e.key === 'Enter' && this.activeIndex >= 0) {
      e.preventDefault();
      this.selectLinkOption(this.linkOptions[this.activeIndex]);
    } else if (e.key === 'Escape') {
      this.linkOpen = false;
    }
  }

  override render() {
    const props = this.resolvedProps;
    if (!props) return nothing;
    const fieldtype = String(props.fieldtype ?? 'Data');
    const readOnly = Boolean(props.readOnly);
    const required = Boolean(props.required);
    const value = props.value;
    const inputId = `${this.uid}-input`;
    const descId = `${this.uid}-desc`;
    const errId = `${this.uid}-err`;
    const listboxId = `${this.uid}-listbox`;
    const describedBy = [
      props.description ? descId : '',
      this.errorMessage ? errId : '',
    ]
      .filter(Boolean)
      .join(' ') || undefined;

    if (fieldtype === 'Check') {
      const checked = Boolean(value);
      return html`
        <div class="field-group">
          <label class="check-wrap" for=${inputId}>
            <input
              id=${inputId}
              name=${props.fieldname}
              type="checkbox"
              .checked=${checked}
              ?disabled=${readOnly}
              ?required=${required}
              aria-invalid=${this.errorMessage ? 'true' : 'false'}
              @change=${(e: Event) => {
                this.touched = true;
                this.commitValue((e.target as HTMLInputElement).checked ? 1 : 0);
              }}
            />
            <span>${props.label}${required ? html`<span class="req-star" aria-hidden="true">*</span>` : nothing}</span>
          </label>
          ${props.description ? html`<span id=${descId} class="hint">${props.description}</span>` : nothing}
        </div>
      `;
    }

    if (readOnly && (fieldtype === 'Currency' || fieldtype === 'Float' || fieldtype === 'Int')) {
      const formatted = formatErpNumber(value, {
        currency: fieldtype === 'Currency' && props.currency ? String(props.currency) : undefined,
        decimals: fieldtype === 'Int' ? 0 : 2,
      });
      return html`
        <div class="field-group">
          <label for=${inputId}>${props.label}</label>
          <div id=${inputId} class="readonly-box a2f-num">${formatted || '—'}</div>
          ${props.description ? html`<span id=${descId} class="hint">${props.description}</span>` : nothing}
        </div>
      `;
    }

    let control;
    if (fieldtype === 'Select') {
      const opts = this.parseSelectOptions(props.options);
      const strVal = value == null ? '' : String(value);
      control = html`
        <select
          id=${inputId}
          name=${props.fieldname}
          class="a2f-select"
          .value=${strVal}
          ?disabled=${readOnly}
          ?required=${required}
          aria-invalid=${this.errorMessage ? 'true' : 'false'}
          aria-describedby=${describedBy ?? nothing}
          @change=${(e: Event) => {
            this.touched = true;
            this.commitValue((e.target as HTMLSelectElement).value);
          }}
        >
          <option value="">Select…</option>
          ${opts.map((opt) => html`<option value=${opt.value} ?selected=${opt.value === strVal}>${opt.label}</option>`)}
        </select>
      `;
    } else if (fieldtype === 'Link') {
      const strVal = this.linkOpen ? this.linkQuery : String(value ?? '');
      control = html`
        <div class="link-box">
          <input
            id=${inputId}
            name=${props.fieldname}
            type="text"
            class="a2f-input"
            role="combobox"
            autocomplete="off"
            autocorrect="off"
            autocapitalize="none"
            spellcheck="false"
            aria-autocomplete="list"
            aria-expanded=${this.linkOpen ? 'true' : 'false'}
            aria-controls=${listboxId}
            aria-invalid=${this.errorMessage ? 'true' : 'false'}
            aria-describedby=${describedBy ?? nothing}
            placeholder=${props.placeholder ?? `Search ${typeof props.options === 'string' ? props.options : props.doctype ?? 'Link'}…`}
            .value=${strVal}
            ?readonly=${readOnly}
            ?required=${required}
            @focus=${() => {
              if (!readOnly && this.bridge) {
                this.linkQuery = String(value ?? '');
                void this.runLinkSearch(this.linkQuery);
              }
            }}
            @input=${(e: Event) => {
              const txt = (e.target as HTMLInputElement).value;
              this.linkQuery = txt;
              this.errorMessage = '';
              this.scheduleLinkSearch(txt);
            }}
            @blur=${() => {
              this.touched = true;
              this.validateValue(this.linkQuery || value);
              setTimeout(() => {
                this.linkOpen = false;
              }, 120);
            }}
            @keydown=${(e: KeyboardEvent) => this.handleLinkKeydown(e)}
          />
          ${this.linkOpen
            ? html`
                <ul id=${listboxId} class="link-dropdown" role="listbox">
                  ${this.linkLoading
                    ? html`<li class="link-option a2f-muted">Searching…</li>`
                    : this.linkOptions.length === 0
                      ? html`<li class="link-option a2f-muted">No matching records</li>`
                      : this.linkOptions.map(
                          (opt, idx) => html`
                            <li
                              class="link-option"
                              role="option"
                              aria-selected=${idx === this.activeIndex ? 'true' : 'false'}
                              @mousedown=${(e: Event) => {
                                e.preventDefault();
                                this.selectLinkOption(opt);
                              }}
                            >
                              <span>${opt.value}</span>
                              ${opt.label && opt.label !== opt.value
                                ? html`<span class="link-option-sub">${opt.label}</span>`
                                : nothing}
                            </li>
                          `,
                        )}
                </ul>
              `
            : nothing}
        </div>
      `;
    } else if (fieldtype === 'Text') {
      control = html`
        <textarea
          id=${inputId}
          name=${props.fieldname}
          class="a2f-textarea"
          rows="3"
          placeholder=${props.placeholder ?? ''}
          .value=${String(value ?? '')}
          ?readonly=${readOnly}
          ?required=${required}
          aria-invalid=${this.errorMessage ? 'true' : 'false'}
          aria-describedby=${describedBy ?? nothing}
          @input=${(e: Event) => {
            this.errorMessage = '';
            this.commitValue((e.target as HTMLTextAreaElement).value);
          }}
          @blur=${(e: Event) => {
            this.touched = true;
            this.validateValue((e.target as HTMLTextAreaElement).value);
          }}
        ></textarea>
      `;
    } else {
      const inputType =
        fieldtype === 'Date'
          ? 'date'
          : fieldtype === 'Int' || fieldtype === 'Float' || fieldtype === 'Currency'
            ? 'number'
            : 'text';
      const step = fieldtype === 'Int' ? '1' : fieldtype === 'Float' || fieldtype === 'Currency' ? 'any' : undefined;
      control = html`
        <input
          id=${inputId}
          name=${props.fieldname}
          type=${inputType}
          step=${step ?? nothing}
          class="a2f-input ${inputType === 'number' ? 'a2f-num' : ''}"
          placeholder=${props.placeholder ?? ''}
          .value=${value == null ? '' : String(value)}
          ?readonly=${readOnly}
          ?required=${required}
          aria-invalid=${this.errorMessage ? 'true' : 'false'}
          aria-describedby=${describedBy ?? nothing}
          @input=${(e: Event) => {
            this.errorMessage = '';
            const raw = (e.target as HTMLInputElement).value;
            const parsed =
              inputType === 'number' ? (raw === '' ? '' : Number(raw)) : raw;
            this.commitValue(parsed);
          }}
          @blur=${(e: Event) => {
            this.touched = true;
            this.validateValue((e.target as HTMLInputElement).value);
          }}
        />
      `;
    }

    return html`
      <div class="field-group">
        <div class="label-row">
          <label for=${inputId}>
            ${props.label ?? props.fieldname}
            ${required ? html`<span class="req-star" aria-hidden="true">*</span>` : nothing}
          </label>
          ${props.currency ? html`<span class="hint a2f-mono">${props.currency}</span>` : nothing}
        </div>
        ${props.description ? html`<span id=${descId} class="hint">${props.description}</span>` : nothing}
        ${control}
        ${this.errorMessage
          ? html`<div id=${errId} class="error-msg" role="status">
              <span aria-hidden="true">!</span>
              <span>${this.errorMessage}</span>
            </div>`
          : nothing}
      </div>
    `;
  }
}

export const ErpFieldImpl: WebComponentImplementation<typeof ErpFieldSchema> = {
  ...ErpFieldApi,
  tagName: 'a2f-erp-field',
  element: ErpFieldElement,
};
