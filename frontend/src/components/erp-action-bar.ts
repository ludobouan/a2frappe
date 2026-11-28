import { css, html, nothing } from 'lit';
import { query, state } from 'lit/decorators.js';
import { z } from 'zod';
import {
  DynamicBooleanSchema,
  DynamicStringSchema,
  DynamicValueSchema,
} from '@a2ui/web_core/v1_0';
import type { WebComponentImplementation } from '@a2ui/web_core/universal';
import { clearSurfaceOverrides, getSurfaceOverrides } from '../catalog/erp-bridge.js';
import { espressoBaseStyles } from '../styles/espresso-lit-styles.js';
import { ErpBaseElement, normalizeArrayProp } from './erp-base-element.js';

export interface ActionBarButton {
  label: string;
  actionName: string;
  variant?: 'primary' | 'secondary' | 'danger' | 'ghost';
  requiresConfirm?: boolean;
  confirmTitle?: string;
  confirmMessage?: string;
  disabled?: boolean;
}

export const ErpActionBarSchema = z.object({
  actions: DynamicValueSchema,
  writeGateToken: DynamicStringSchema.optional(),
  summaryText: DynamicStringSchema.optional(),
  disabled: DynamicBooleanSchema.optional(),
});

export const ErpActionBarApi = {
  name: 'ErpActionBar',
  schema: ErpActionBarSchema,
};

export class ErpActionBarElement extends ErpBaseElement<typeof ErpActionBarApi> {
  protected override readonly api = ErpActionBarApi;

  @state() private pendingAction: ActionBarButton | null = null;
  @state() private submitting = false;
  @state() private commitFeedback: { ok: boolean; text: string } | null = null;
  @query('dialog') private confirmDialog?: HTMLDialogElement;

  static override styles = [
    espressoBaseStyles,
    css`
      .action-bar {
        position: sticky;
        bottom: 0;
        z-index: 10;
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 10px;
        padding: 12px 14px;
        background: var(--a2f-bg-secondary, #f8f8f7);
        border: 1px solid var(--a2f-border-primary, #d4d4d1);
        border-radius: var(--a2f-radius-lg, 10px);
      }

      .summary {
        display: flex;
        flex-direction: column;
        gap: 2px;
        min-width: 180px;
        flex: 1;
      }

      .buttons {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
        align-items: center;
      }

      .feedback {
        margin-top: 6px;
        font-size: 0.8125rem;
      }

      .feedback--ok {
        color: var(--a2f-text-success, #15803d);
      }

      .feedback--err {
        color: var(--a2f-text-danger, #b91c1c);
      }

      dialog:modal {
        overscroll-behavior: contain;
        max-width: min(440px, calc(100vw - 32px));
        padding: 18px 20px;
        border-radius: var(--a2f-radius-lg, 10px);
        border: 1px solid var(--a2f-border-primary, #d4d4d1);
        background: var(--a2f-bg-primary, #ffffff);
        color: var(--a2f-text-primary, #171717);
      }

      dialog::backdrop {
        overflow: hidden;
        overscroll-behavior: contain;
        background: rgba(0, 0, 0, 0.45);
      }

      .dialog-title {
        margin: 0 0 8px;
        font-size: 1rem;
        font-weight: 650;
      }

      .dialog-body {
        margin: 0 0 16px;
        color: var(--a2f-text-secondary, #525252);
      }

      .dialog-actions {
        display: flex;
        justify-content: flex-end;
        gap: 8px;
      }
    `,
  ];

  private shouldCommitViaBridge(btn: ActionBarButton): boolean {
    const token = this.resolvedProps?.writeGateToken;
    if (!token || !this.bridge) return false;
    return (
      btn.requiresConfirm === true ||
      btn.actionName === 'commit' ||
      btn.actionName === 'confirm' ||
      btn.actionName === 'a2f_commit_action'
    );
  }

  private async executeAction(btn: ActionBarButton): Promise<void> {
    if (this.submitting) return;
    const token = this.resolvedProps?.writeGateToken ? String(this.resolvedProps.writeGateToken) : '';
    const overrides = getSurfaceOverrides(this.surfaceId);

    if (this.shouldCommitViaBridge(btn)) {
      this.submitting = true;
      this.commitFeedback = null;
      try {
        const res = await this.bridge!.commitAction({ token, overrides });
        if (res.ok) {
          clearSurfaceOverrides(this.surfaceId);
        }
        this.commitFeedback = res.ok
          ? {
              ok: true,
              text:
                res.message ||
                `Created ${res.doctype ?? 'document'} ${res.docname ?? ''}`.trim(),
            }
          : { ok: false, text: res.error || res.message || 'Commit failed' };
      } catch (err) {
        this.commitFeedback = {
          ok: false,
          text: err instanceof Error ? err.message : 'Commit request failed',
        };
      } finally {
        this.submitting = false;
      }
    }

    await this.dispatchErpAction(btn.actionName, {
      writeGateToken: token || undefined,
      overrides,
    });
  }

  private handleButtonClick(btn: ActionBarButton): void {
    if (btn.requiresConfirm && this.confirmDialog?.showModal) {
      this.pendingAction = btn;
      this.confirmDialog.returnValue = '';
      this.confirmDialog.showModal();
      return;
    }
    void this.executeAction(btn);
  }

  private handleDialogClose(): void {
    const dialog = this.confirmDialog;
    if (!dialog) return;
    const choice = dialog.returnValue;
    dialog.returnValue = '';
    const action = this.pendingAction;
    this.pendingAction = null;
    if (choice === 'confirm' && action) {
      void this.executeAction(action);
    }
  }

  override render() {
    const props = this.resolvedProps;
    if (!props) return nothing;
    const actions = normalizeArrayProp<ActionBarButton>(props.actions);
    const barDisabled = Boolean(props.disabled) || this.submitting;

    return html`
      <div class="action-bar" aria-busy=${this.submitting ? 'true' : 'false'}>
        <div class="summary">
          ${props.summaryText ? html`<span>${props.summaryText}</span>` : nothing}
          ${props.writeGateToken
            ? html`<span class="a2f-muted a2f-mono">Write-gated · single-use confirmation</span>`
            : nothing}
          ${this.commitFeedback
            ? html`<div
                role="status"
                class="feedback ${this.commitFeedback.ok ? 'feedback--ok' : 'feedback--err'}"
              >
                ${this.commitFeedback.text}
              </div>`
            : nothing}
        </div>
        <div class="buttons">
          ${actions.map((btn) => {
            const variant = btn.variant ?? 'secondary';
            const cls =
              variant === 'primary'
                ? 'a2f-btn a2f-btn--primary'
                : variant === 'danger'
                  ? 'a2f-btn a2f-btn--danger'
                  : variant === 'ghost'
                    ? 'a2f-btn a2f-btn--ghost'
                    : 'a2f-btn';
            return html`
              <button
                type="button"
                class=${cls}
                ?disabled=${barDisabled || Boolean(btn.disabled)}
                @click=${() => this.handleButtonClick(btn)}
              >
                ${this.submitting && this.shouldCommitViaBridge(btn) ? 'Committing…' : btn.label}
              </button>
            `;
          })}
        </div>
      </div>

      <dialog aria-labelledby="a2f-confirm-title" @close=${() => this.handleDialogClose()}>
        <h1 id="a2f-confirm-title" class="dialog-title">
          ${this.pendingAction?.confirmTitle ?? `Confirm ${this.pendingAction?.label ?? 'Action'}`}
        </h1>
        <p class="dialog-body">
          ${this.pendingAction?.confirmMessage ??
          props.summaryText ??
          'This will write the reviewed document into ERPNext.'}
        </p>
        <form method="dialog" class="dialog-actions">
          <button type="submit" value="cancel" class="a2f-btn" autofocus>Cancel</button>
          <button type="submit" value="confirm" class="a2f-btn a2f-btn--primary">
            ${this.pendingAction?.label ?? 'Confirm'}
          </button>
        </form>
      </dialog>
    `;
  }
}

export const ErpActionBarImpl: WebComponentImplementation<typeof ErpActionBarSchema> = {
  ...ErpActionBarApi,
  tagName: 'a2f-erp-action-bar',
  element: ErpActionBarElement,
};
