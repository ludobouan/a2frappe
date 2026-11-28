import { css, html, nothing } from 'lit';
import { z } from 'zod';
import { DynamicStringSchema, DynamicValueSchema } from '@a2ui/web_core/v1_0';
import type { WebComponentImplementation } from '@a2ui/web_core/universal';
import { espressoBaseStyles } from '../styles/espresso-lit-styles.js';
import { ErpBaseElement, normalizeArrayProp } from './erp-base-element.js';

export const ErpStatusBannerSchema = z.object({
  severity: DynamicStringSchema.optional(),
  title: DynamicStringSchema,
  message: DynamicStringSchema.optional(),
  details: DynamicValueSchema.optional(),
});

export const ErpStatusBannerApi = {
  name: 'ErpStatusBanner',
  schema: ErpStatusBannerSchema,
};

type Severity = 'info' | 'success' | 'warning' | 'danger';

export class ErpStatusBannerElement extends ErpBaseElement<typeof ErpStatusBannerApi> {
  protected override readonly api = ErpStatusBannerApi;

  static override styles = [
    espressoBaseStyles,
    css`
      .banner {
        display: flex;
        gap: 10px;
        align-items: flex-start;
        padding: 12px 14px;
        border-radius: var(--a2f-radius-md, 8px);
        border: 1px solid var(--a2f-border-info, #93c5fd);
        background: var(--a2f-bg-info, #eff6ff);
        color: var(--a2f-text-info, #1d4ed8);
      }

      .banner--success {
        border-color: var(--a2f-border-success, #86efac);
        background: var(--a2f-bg-success, #ecfdf3);
        color: var(--a2f-text-success, #15803d);
      }

      .banner--warning {
        border-color: var(--a2f-border-warning, #fcd34d);
        background: var(--a2f-bg-warning, #fffbeb);
        color: var(--a2f-text-warning, #a16207);
      }

      .banner--danger {
        border-color: var(--a2f-border-danger, #fca5a5);
        background: var(--a2f-bg-danger, #fef2f2);
        color: var(--a2f-text-danger, #b91c1c);
      }

      .icon {
        flex-shrink: 0;
        margin-top: 2px;
      }

      .body {
        min-width: 0;
        flex: 1;
      }

      .title-row {
        display: flex;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
        font-weight: 600;
      }

      .severity-tag {
        font-size: 0.6875rem;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        padding: 1px 6px;
        border-radius: 4px;
        border: 1px solid currentColor;
      }

      .message {
        margin: 4px 0 0;
        color: var(--a2f-text-primary, #171717);
      }

      .details {
        margin: 6px 0 0;
        padding-inline-start: 18px;
        color: var(--a2f-text-secondary, #525252);
        font-size: 0.8125rem;
      }

      .details li + li {
        margin-top: 2px;
      }
    `,
  ];

  private normalizeSeverity(val: unknown): Severity {
    const s = String(val ?? 'info').toLowerCase();
    if (s === 'success' || s === 'warning' || s === 'danger') {
      return s;
    }
    return 'info';
  }

  private renderIcon(severity: Severity) {
    switch (severity) {
      case 'success':
        return html`<svg class="icon" width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <circle cx="10" cy="10" r="8.5" stroke="currentColor" stroke-width="1.5" />
          <path d="M6.5 10.2L8.8 12.5L13.5 7.5" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
        </svg>`;
      case 'warning':
        return html`<svg class="icon" width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <path d="M10 2.5L18 16.5H2L10 2.5Z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" />
          <path d="M10 8V11.5M10 14H10.01" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" />
        </svg>`;
      case 'danger':
        return html`<svg class="icon" width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <circle cx="10" cy="10" r="8.5" stroke="currentColor" stroke-width="1.5" />
          <path d="M7.2 7.2L12.8 12.8M12.8 7.2L7.2 12.8" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" />
        </svg>`;
      default:
        return html`<svg class="icon" width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <circle cx="10" cy="10" r="8.5" stroke="currentColor" stroke-width="1.5" />
          <path d="M10 9V14M10 6.5H10.01" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" />
        </svg>`;
    }
  }

  override render() {
    const props = this.resolvedProps;
    if (!props) return nothing;
    const severity = this.normalizeSeverity(props.severity);
    const details = normalizeArrayProp<unknown>(props.details).map((d) => String(d));
    const role = severity === 'danger' ? 'alert' : 'status';

    return html`
      <div class="banner banner--${severity}" role=${role}>
        ${this.renderIcon(severity)}
        <div class="body">
          <div class="title-row">
            <span class="severity-tag">${severity}</span>
            <span>${props.title ?? ''}</span>
          </div>
          ${props.message ? html`<p class="message">${props.message}</p>` : nothing}
          ${details.length > 0
            ? html`<ul class="details">
                ${details.map((item) => html`<li>${item}</li>`)}
              </ul>`
            : nothing}
        </div>
      </div>
    `;
  }
}

export const ErpStatusBannerImpl: WebComponentImplementation<typeof ErpStatusBannerSchema> = {
  ...ErpStatusBannerApi,
  tagName: 'a2f-erp-status-banner',
  element: ErpStatusBannerElement,
};
