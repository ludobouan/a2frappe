import { css, html, nothing } from 'lit';
import { z } from 'zod';
import { ActionSchema, DynamicValueSchema } from '@a2ui/web_core/v1_0';
import type { WebComponentImplementation } from '@a2ui/web_core/universal';
import { espressoBaseStyles } from '../styles/espresso-lit-styles.js';
import { ErpBaseElement, normalizeArrayProp } from './erp-base-element.js';

export interface KanbanColumn {
  id: string;
  title: string;
}

export interface KanbanCard {
  name: string;
  title: string;
  subtitle?: string;
  stage: string;
  status?: string;
}

export const ErpKanbanSchema = z.object({
  doctype: z.string(),
  groupField: z.string(),
  columns: DynamicValueSchema,
  cards: DynamicValueSchema,
  onCardAction: z.union([z.string(), ActionSchema]).optional(),
});

export const ErpKanbanApi = {
  name: 'ErpKanban',
  schema: ErpKanbanSchema,
};

export class ErpKanbanElement extends ErpBaseElement<typeof ErpKanbanApi> {
  protected override readonly api = ErpKanbanApi;

  static override styles = [
    espressoBaseStyles,
    css`
      .board {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
        gap: 12px;
      }

      .lane {
        background: var(--a2f-bg-secondary, #f8f8f7);
        border: 1px solid var(--a2f-border-secondary, #e5e5e2);
        border-radius: var(--a2f-radius-md, 8px);
        padding: 10px;
        display: flex;
        flex-direction: column;
        gap: 8px;
      }

      .lane-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        font-weight: 600;
        font-size: 0.8125rem;
      }

      .k-card {
        width: 100%;
        text-align: start;
        background: var(--a2f-bg-primary, #ffffff);
        border: 1px solid var(--a2f-border-secondary, #e5e5e2);
        border-radius: var(--a2f-radius-sm, 6px);
        padding: 10px;
        cursor: pointer;
        font: inherit;
        color: inherit;
        display: flex;
        flex-direction: column;
        gap: 4px;
      }

      .k-card:hover {
        border-color: var(--a2f-border-primary, #d4d4d1);
        background: var(--a2f-bg-tertiary, #f1f0ee);
      }

      .k-title {
        font-weight: 600;
        font-size: 0.8125rem;
      }
    `,
  ];

  private selectCard(card: KanbanCard): void {
    const props = this.resolvedProps;
    if (typeof props?.onCardAction === 'function') {
      void (props.onCardAction as () => Promise<void>)();
      return;
    }
    const actionName =
      typeof props?.onCardAction === 'string' && props.onCardAction
        ? props.onCardAction
        : 'select_card';
    void this.dispatchErpAction(actionName, {
      doctype: props?.doctype,
      groupField: props?.groupField,
      name: card.name,
      stage: card.stage,
      card,
    });
  }

  override render() {
    const props = this.resolvedProps;
    if (!props) return nothing;
    const columns = normalizeArrayProp<KanbanColumn>(props.columns);
    const cards = normalizeArrayProp<KanbanCard>(props.cards);

    return html`
      <div class="board" role="region" aria-label=${`${props.doctype} Kanban`}>
        ${columns.map((col) => {
          const laneCards = cards.filter((c) => c.stage === col.id);
          return html`
            <section class="lane" aria-label=${col.title}>
              <div class="lane-head">
                <span>${col.title}</span>
                <span class="a2f-badge a2f-num">${laneCards.length}</span>
              </div>
              ${laneCards.length === 0
                ? html`<div class="a2f-muted">No items</div>`
                : laneCards.map(
                    (card) => html`
                      <button type="button" class="k-card" @click=${() => this.selectCard(card)}>
                        <span class="k-title">${card.title}</span>
                        <span class="a2f-mono a2f-muted">${card.name}</span>
                        ${card.subtitle ? html`<span class="a2f-muted">${card.subtitle}</span>` : nothing}
                        ${card.status ? html`<span class="a2f-badge">${card.status}</span>` : nothing}
                      </button>
                    `,
                  )}
            </section>
          `;
        })}
      </div>
    `;
  }
}

export const ErpKanbanImpl: WebComponentImplementation<typeof ErpKanbanSchema> = {
  ...ErpKanbanApi,
  tagName: 'a2f-erp-kanban',
  element: ErpKanbanElement,
};
