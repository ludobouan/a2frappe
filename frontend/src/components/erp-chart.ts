import { css, html, nothing } from 'lit';
import { state } from 'lit/decorators.js';
import { z } from 'zod';
import { DynamicStringSchema, DynamicValueSchema } from '@a2ui/web_core/v1_0';
import type { WebComponentImplementation } from '@a2ui/web_core/universal';
import { espressoBaseStyles } from '../styles/espresso-lit-styles.js';
import { ErpBaseElement, formatErpNumber, normalizeArrayProp } from './erp-base-element.js';

export interface ChartSeriesItem {
  name: string;
  values: number[];
  color?: string;
}

export const ErpChartSchema = z.object({
  chartType: DynamicStringSchema.optional(),
  title: DynamicStringSchema.optional(),
  labels: DynamicValueSchema,
  series: DynamicValueSchema,
  unit: DynamicStringSchema.optional(),
});

export const ErpChartApi = {
  name: 'ErpChart',
  schema: ErpChartSchema,
};

const ESPRESSO_CHART_PALETTE = [
  '#2563eb',
  '#15803d',
  '#d97706',
  '#b91c1c',
  '#6d28d9',
  '#0f766e',
];

/**
 * Pure inline SVG chart component (bar, line, donut) with zero external CDN dependencies.
 */
export class ErpChartElement extends ErpBaseElement<typeof ErpChartApi> {
  protected override readonly api = ErpChartApi;

  @state() private activeInfo = '';

  static override styles = [
    espressoBaseStyles,
    css`
      .chart-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        margin-bottom: 10px;
      }

      .chart-readout {
        font-size: 0.75rem;
        color: var(--a2f-text-secondary, #525252);
        min-height: 18px;
      }

      .chart-svg {
        display: block;
        width: 100%;
        height: auto;
        overflow: visible;
      }

      .legend {
        display: flex;
        flex-wrap: wrap;
        gap: 12px;
        margin-top: 10px;
        font-size: 0.75rem;
        color: var(--a2f-text-secondary, #525252);
      }

      .legend-item {
        display: inline-flex;
        align-items: center;
        gap: 6px;
      }

      .swatch {
        width: 10px;
        height: 10px;
        border-radius: 3px;
        display: inline-block;
      }

      .axis-text {
        fill: var(--a2f-text-secondary, #525252);
        font-size: 11px;
        font-family: var(--a2f-font-sans, sans-serif);
      }

      .grid-line {
        stroke: var(--a2f-border-secondary, #e5e5e2);
        stroke-width: 1;
      }

      .bar-rect:focus-visible,
      .donut-slice:focus-visible,
      .line-point:focus-visible {
        outline: 2px solid var(--a2f-ring-primary, #2563eb);
      }
    `,
  ];

  private normalizeSeries(raw: unknown): ChartSeriesItem[] {
    if (!Array.isArray(raw)) return [];
    if (raw.length > 0 && typeof raw[0] === 'number') {
      return [{ name: 'Value', values: raw.map((n) => Number(n) || 0) }];
    }
    return raw.map((item, idx) => {
      const obj = (item ?? {}) as Record<string, unknown>;
      const vals = Array.isArray(obj.values) ? obj.values.map((v) => Number(v) || 0) : [];
      return {
        name: String(obj.name ?? `Series ${idx + 1}`),
        values: vals,
        color: typeof obj.color === 'string' ? obj.color : undefined,
      };
    });
  }

  private renderBarChart(labels: string[], series: ChartSeriesItem[], unit: string) {
    const width = 460;
    const height = 200;
    const padL = 42;
    const padR = 14;
    const padT = 14;
    const padB = 30;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const allVals = series.flatMap((s) => s.values);
    const maxVal = Math.max(1, ...allVals);
    const groupCount = Math.max(1, labels.length);
    const groupW = plotW / groupCount;
    const barW = Math.max(6, Math.min(28, (groupW - 10) / Math.max(1, series.length)));

    return html`
      <svg
        class="chart-svg"
        viewBox="0 0 ${width} ${height}"
        role="img"
        aria-label=${`${this.resolvedProps?.title ?? 'Bar chart'} (${labels.join(', ')})`}
      >
        ${[0, 0.5, 1].map((t) => {
          const y = padT + plotH * (1 - t);
          return html`
            <line class="grid-line" x1=${padL} y1=${y} x2=${width - padR} y2=${y} />
            <text class="axis-text" x=${padL - 6} y=${y + 4} text-anchor="end">
              ${formatErpNumber(maxVal * t)}
            </text>
          `;
        })}
        ${labels.map((label, gi) => {
          const groupStart = padL + gi * groupW + (groupW - barW * series.length) / 2;
          return html`
            ${series.map((s, si) => {
              const val = s.values[gi] ?? 0;
              const barH = Math.max(1, (val / maxVal) * plotH);
              const x = groupStart + si * barW;
              const y = padT + plotH - barH;
              const color = s.color ?? ESPRESSO_CHART_PALETTE[si % ESPRESSO_CHART_PALETTE.length];
              const info = `${s.name} · ${label}: ${formatErpNumber(val)}${unit ? ` ${unit}` : ''}`;
              return html`
                <rect
                  class="bar-rect"
                  x=${x.toFixed(1)}
                  y=${y.toFixed(1)}
                  width=${Math.max(4, barW - 2).toFixed(1)}
                  height=${barH.toFixed(1)}
                  rx="3"
                  fill=${color}
                  tabindex="0"
                  aria-label=${info}
                  @mouseenter=${() => (this.activeInfo = info)}
                  @focus=${() => (this.activeInfo = info)}
                >
                  <title>${info}</title>
                </rect>
              `;
            })}
            <text class="axis-text" x=${padL + gi * groupW + groupW / 2} y=${height - 8} text-anchor="middle">
              ${label}
            </text>
          `;
        })}
      </svg>
    `;
  }

  private renderLineChart(labels: string[], series: ChartSeriesItem[], unit: string) {
    const width = 460;
    const height = 200;
    const padL = 42;
    const padR = 16;
    const padT = 14;
    const padB = 30;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const allVals = series.flatMap((s) => s.values);
    const maxVal = Math.max(1, ...allVals);
    const minVal = Math.min(0, ...allVals);
    const span = maxVal - minVal || 1;
    const count = Math.max(2, labels.length);

    return html`
      <svg
        class="chart-svg"
        viewBox="0 0 ${width} ${height}"
        role="img"
        aria-label=${`${this.resolvedProps?.title ?? 'Line chart'} (${labels.join(', ')})`}
      >
        ${[0, 0.5, 1].map((t) => {
          const y = padT + plotH * (1 - t);
          return html`
            <line class="grid-line" x1=${padL} y1=${y} x2=${width - padR} y2=${y} />
            <text class="axis-text" x=${padL - 6} y=${y + 4} text-anchor="end">
              ${formatErpNumber(minVal + span * t)}
            </text>
          `;
        })}
        ${series.map((s, si) => {
          const color = s.color ?? ESPRESSO_CHART_PALETTE[si % ESPRESSO_CHART_PALETTE.length];
          const pts = s.values.map((val, i) => {
            const x = padL + (i / (count - 1)) * plotW;
            const y = padT + plotH - ((val - minVal) / span) * plotH;
            return { x, y, val, label: labels[i] ?? String(i + 1) };
          });
          const path = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
          return html`
            <polyline fill="none" stroke=${color} stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" points=${path} />
            ${pts.map((p) => {
              const info = `${s.name} · ${p.label}: ${formatErpNumber(p.val)}${unit ? ` ${unit}` : ''}`;
              return html`
                <circle
                  class="line-point"
                  cx=${p.x.toFixed(1)}
                  cy=${p.y.toFixed(1)}
                  r="4"
                  fill=${color}
                  tabindex="0"
                  aria-label=${info}
                  @mouseenter=${() => (this.activeInfo = info)}
                  @focus=${() => (this.activeInfo = info)}
                >
                  <title>${info}</title>
                </circle>
              `;
            })}
          `;
        })}
        ${labels.map((label, i) => {
          const x = padL + (i / (count - 1)) * plotW;
          return html`<text class="axis-text" x=${x.toFixed(1)} y=${height - 8} text-anchor="middle">${label}</text>`;
        })}
      </svg>
    `;
  }

  private renderDonutChart(labels: string[], series: ChartSeriesItem[], unit: string) {
    const values = series[0]?.values ?? [];
    const total = values.reduce((acc, v) => acc + Math.max(0, v), 0) || 1;
    const radius = 64;
    const circumference = 2 * Math.PI * radius;
    let offset = 0;

    return html`
      <svg
        class="chart-svg"
        viewBox="0 0 220 180"
        style="max-width: 240px;"
        role="img"
        aria-label=${`${this.resolvedProps?.title ?? 'Donut chart'}`}
      >
        <g transform="translate(110, 90) rotate(-90)">
          ${values.map((val, idx) => {
            const safeVal = Math.max(0, val);
            const dash = (safeVal / total) * circumference;
            const color = ESPRESSO_CHART_PALETTE[idx % ESPRESSO_CHART_PALETTE.length];
            const label = labels[idx] ?? `Slice ${idx + 1}`;
            const info = `${label}: ${formatErpNumber(safeVal)}${unit ? ` ${unit}` : ''} (${Math.round((safeVal / total) * 100)}%)`;
            const el = html`
              <circle
                class="donut-slice"
                r=${radius}
                cx="0"
                cy="0"
                fill="transparent"
                stroke=${color}
                stroke-width="24"
                stroke-dasharray="${dash.toFixed(2)} ${circumference.toFixed(2)}"
                stroke-dashoffset=${(-offset).toFixed(2)}
                tabindex="0"
                aria-label=${info}
                @mouseenter=${() => (this.activeInfo = info)}
                @focus=${() => (this.activeInfo = info)}
              >
                <title>${info}</title>
              </circle>
            `;
            offset += dash;
            return el;
          })}
        </g>
        <text x="110" y="94" text-anchor="middle" class="axis-text" style="font-weight: 600; font-size: 13px;">
          ${formatErpNumber(total)}${unit ? ` ${unit}` : ''}
        </text>
      </svg>
    `;
  }

  override render() {
    const props = this.resolvedProps;
    if (!props) return nothing;
    const chartType = String(props.chartType ?? 'bar').toLowerCase();
    const labels = normalizeArrayProp<unknown>(props.labels).map((l) => String(l));
    const series = this.normalizeSeries(props.series);
    const unit = props.unit ? String(props.unit) : '';

    return html`
      <div class="a2f-card">
        <div class="chart-header">
          <h3 class="a2f-heading">${props.title ?? 'Chart'}</h3>
          <span class="chart-readout a2f-num">${this.activeInfo}</span>
        </div>
        ${chartType === 'donut'
          ? this.renderDonutChart(labels, series, unit)
          : chartType === 'line'
            ? this.renderLineChart(labels, series, unit)
            : this.renderBarChart(labels, series, unit)}
        <div class="legend">
          ${(chartType === 'donut'
            ? labels.map((l, idx) => ({
                name: l,
                color: ESPRESSO_CHART_PALETTE[idx % ESPRESSO_CHART_PALETTE.length],
              }))
            : series.map((s, idx) => ({
                name: s.name,
                color: s.color ?? ESPRESSO_CHART_PALETTE[idx % ESPRESSO_CHART_PALETTE.length],
              }))
          ).map(
            (item) => html`
              <span class="legend-item">
                <span class="swatch" style="background:${item.color}"></span>
                <span>${item.name}</span>
              </span>
            `,
          )}
        </div>
      </div>
    `;
  }
}

export const ErpChartImpl: WebComponentImplementation<typeof ErpChartSchema> = {
  ...ErpChartApi,
  tagName: 'a2f-erp-chart',
  element: ErpChartElement,
};
