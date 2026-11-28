import { css, html, nothing } from 'lit';
import { z } from 'zod';
import { DynamicStringSchema, DynamicValueSchema } from '@a2ui/web_core/v1_0';
import type { WebComponentImplementation } from '@a2ui/web_core/universal';
import { espressoBaseStyles } from '../styles/espresso-lit-styles.js';
import { ErpBaseElement, normalizeArrayProp } from './erp-base-element.js';

export interface TimelineEvent {
  timestamp: string;
  actor: string;
  title: string;
  detail?: string;
  tone?: 'info' | 'success' | 'warning' | 'danger' | 'neutral';
}

export const ErpTimelineSchema = z.object({
  title: DynamicStringSchema.optional(),
  events: DynamicValueSchema,
});

export const ErpTimelineApi = {
  name: 'ErpTimeline',
  schema: ErpTimelineSchema,
};

export class ErpTimelineElement extends ErpBaseElement<typeof ErpTimelineApi> {
  protected override readonly api = ErpTimelineApi;

  static override styles = [
    espressoBaseStyles,
    css`
      .timeline-list {
        list-style: none;
        margin: 12px 0 0;
        padding: 0;
      }

      .timeline-item {
        position: relative;
        padding-inline-start: 22px;
        padding-bottom: 14px;
      }

      .timeline-item:not(:last-child)::before {
        content: "";
        position: absolute;
        inset-inline-start: 5px;
        top: 14px;
        bottom: 0;
        width: 1px;
        background: var(--a2f-border-secondary, #e5e5e2);
      }

      .timeline-item:last-child {
        padding-bottom: 0;
      }

      .dot {
        position: absolute;
        inset-inline-start: 0;
        top: 4px;
        width: 11px;
        height: 11px;
        border-radius: 50%;
        border: 2px solid var(--a2f-border-primary, #d4d4d1);
        background: var(--a2f-bg-primary, #ffffff);
      }

      .dot--info {
        border-color: var(--a2f-text-info, #1d4ed8);
      }
      .dot--success {
        border-color: var(--a2f-text-success, #15803d);
      }
      .dot--warning {
        border-color: var(--a2f-text-warning, #a16207);
      }
      .dot--danger {
        border-color: var(--a2f-text-danger, #b91c1c);
      }

      .meta {
        display: flex;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
        font-size: 0.75rem;
        color: var(--a2f-text-secondary, #525252);
      }

      .event-title {
        font-weight: 600;
        margin-top: 2px;
      }

      .event-detail {
        margin-top: 2px;
        color: var(--a2f-text-secondary, #525252);
        font-size: 0.8125rem;
      }
    `,
  ];

  override render() {
    const props = this.resolvedProps;
    if (!props) return nothing;
    const events = normalizeArrayProp<TimelineEvent>(props.events);

    return html`
      <div class="a2f-card">
        <h3 class="a2f-heading">${props.title ?? 'Activity Timeline'}</h3>
        ${events.length === 0
          ? html`<p class="a2f-muted">No recorded activity yet.</p>`
          : html`
              <ol class="timeline-list">
                ${events.map((ev) => {
                  const tone = ev.tone ?? 'neutral';
                  return html`
                    <li class="timeline-item">
                      <span class="dot dot--${tone}" aria-hidden="true"></span>
                      <div class="meta">
                        <time datetime=${ev.timestamp}>${ev.timestamp}</time>
                        <span>·</span>
                        <span>${ev.actor}</span>
                      </div>
                      <div class="event-title">${ev.title}</div>
                      ${ev.detail ? html`<div class="event-detail">${ev.detail}</div>` : nothing}
                    </li>
                  `;
                })}
              </ol>
            `}
      </div>
    `;
  }
}

export const ErpTimelineImpl: WebComponentImplementation<typeof ErpTimelineSchema> = {
  ...ErpTimelineApi,
  tagName: 'a2f-erp-timeline',
  element: ErpTimelineElement,
};
