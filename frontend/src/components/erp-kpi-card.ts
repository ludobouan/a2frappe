import { css, html, nothing } from 'lit';
import { z } from 'zod';
import { DynamicStringSchema, DynamicValueSchema } from '@a2ui/web_core/v1_0';
import type { WebComponentImplementation } from '@a2ui/web_core/universal';
import { espressoBaseStyles } from '../styles/espresso-lit-styles.js';
import { ErpBaseElement, formatErpNumber, normalizeArrayProp } from './erp-base-element.js';

export const ErpKpiCardSchema = z.object({
  label: DynamicStringSchema,
  value: DynamicValueSchema,
  currency: DynamicStringSchema.optional(),
  unit: DynamicStringSchema.optional(),
  delta: DynamicStringSchema.optional(),
  trend: DynamicStringSchema.optional(),
  sparkline: DynamicValueSchema.optional(),
  subtitle: DynamicStringSchema.optional(),
});

export const ErpKpiCardApi = {
  name: 'ErpKpiCard',
  schema: ErpKpiCardSchema,
};

type Trend = 'up' | 'down' | 'flat';

export class ErpKpiCardElement extends ErpBaseElement<typeof ErpKpiCardApi> {
  protected override readonly api = ErpKpiCardApi;

  static override styles = [
    espressoBaseStyles,
    css`
      .kpi-card {
        display: flex;
        flex-direction: column;
        gap: 6px;
        min-width: 150px;
      }

      .kpi-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
      }

      .kpi-label {
        font-size: 0.75rem;
        font-weight: 500;
        color: var(--a2f-text-secondary, #525252);
        text-transform: uppercase;
        letter-spacing: 0.03em;
      }

      .kpi-value-row {
        display: flex;
        align-items: baseline;
        justify-content: space-between;
        gap: 10px;
      }

      .kpi-value {
        font-size: 1.375rem;
        font-weight: 650;
        color: var(--a2f-text-primary, #171717);
        line-height: 1.2;
      }

      .kpi-unit {
        font-size: 0.8125rem;
        font-weight: 500;
        color: var(--a2f-text-secondary, #525252);
        margin-inline-start: 4px;
      }

      .kpi-footer {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        min-height: 20px;
      }

      .sparkline {
        flex-shrink: 0;
        color: var(--a2f-text-info, #1d4ed8);
      }
    `,
  ];

  private normalizeTrend(val: unknown): Trend {
    const s = String(val ?? 'flat').toLowerCase();
    if (s === 'up' || s === 'down') return s;
    return 'flat';
  }

  private renderTrendIcon(trend: Trend) {
    if (trend === 'up') {
      return html`<svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
        <path d="M2.5 7.5L6 4L9.5 7.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
      </svg>`;
    }
    if (trend === 'down') {
      return html`<svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
        <path d="M2.5 4.5L6 8L9.5 4.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
      </svg>`;
    }
    return html`<svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
      <path d="M2.5 6H9.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" />
    </svg>`;
  }

  private renderSparkline(points: number[]) {
    if (points.length < 2) return nothing;
    const width = 64;
    const height = 22;
    const min = Math.min(...points);
    const max = Math.max(...points);
    const span = max - min || 1;
    const coords = points
      .map((pt, idx) => {
        const x = (idx / (points.length - 1)) * (width - 4) + 2;
        const y = height - 3 - ((pt - min) / span) * (height - 6);
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(' ');
    return html`<svg
      class="sparkline"
      width=${width}
      height=${height}
      viewBox="0 0 ${width} ${height}"
      fill="none"
      aria-hidden="true"
    >
      <polyline points=${coords} stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" />
    </svg>`;
  }

  override render() {
    const props = this.resolvedProps;
    if (!props) return nothing;

    const trend = this.normalizeTrend(props.trend);
    const rawVal = props.value;
    const formattedValue =
      typeof rawVal === 'number'
        ? formatErpNumber(rawVal, { currency: props.currency ? String(props.currency) : undefined })
        : rawVal != null && props.currency && !Number.isNaN(Number(rawVal))
          ? formatErpNumber(Number(rawVal), { currency: String(props.currency) })
          : String(rawVal ?? '—');

    const spark = normalizeArrayProp<unknown>(props.sparkline)
      .map((v) => Number(v))
      .filter((v) => !Number.isNaN(v));

    const badgeVariant =
      trend === 'up' ? 'success' : trend === 'down' ? 'danger' : 'info';

    return html`
      <div class="a2f-card kpi-card">
        <div class="kpi-top">
          <span class="kpi-label">${props.label ?? ''}</span>
          ${props.delta
            ? html`<span class="a2f-badge a2f-badge--${badgeVariant} a2f-num">
                ${this.renderTrendIcon(trend)}
                <span>${props.delta}</span>
              </span>`
            : nothing}
        </div>
        <div class="kpi-value-row">
          <div class="kpi-value a2f-num">
            <span>${formattedValue}</span>
            ${props.unit ? html`<span class="kpi-unit">${props.unit}</span>` : nothing}
          </div>
          ${this.renderSparkline(spark)}
        </div>
        ${props.subtitle
          ? html`<div class="kpi-footer"><span class="a2f-muted">${props.subtitle}</span></div>`
          : nothing}
      </div>
    `;
  }
}

export const ErpKpiCardImpl: WebComponentImplementation<typeof ErpKpiCardSchema> = {
  ...ErpKpiCardApi,
  tagName: 'a2f-erp-kpi-card',
  element: ErpKpiCardElement,
};
