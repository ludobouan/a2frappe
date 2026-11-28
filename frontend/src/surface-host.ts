import { LitElement, css, html, nothing, type PropertyValues } from 'lit';
import { customElement, property, state } from 'lit/decorators.js';
import '@a2ui/lit';
import type { ActionPayload, MessageProcessor, SurfaceModel } from '@a2ui/web_core';
import type { WebComponentImplementation } from '@a2ui/web_core/universal';
import {
  clearErpBridges,
  clearSurfaceOverrides,
  setErpBridge,
  type ErpBridge,
  type HostCapabilitiesSummary,
} from './catalog/erp-bridge.js';
import {
  createErpMessageProcessor,
  registerErpNextComponents,
} from './catalog/erpnext-catalog.js';
import { espressoBaseStyles } from './styles/espresso-lit-styles.js';

export interface SurfaceHostActionEventDetail {
  action: ActionPayload;
}

/**
 * Reusable host component (`<a2f-surface-host>`) that wires an A2UI v1.0
 * MessageProcessor, the 12 Frappe Espresso components + basicCatalog,
 * host capabilities, and an ErpBridge into `<a2ui-surface>`.
 *
 * Shared by both the MCP App single-file bundle and the Frappe Desk ES module.
 */
@customElement('a2f-surface-host')
export class A2fSurfaceHost extends LitElement {
  @property({ type: Array }) accessor messages: unknown[] = [];
  @property({ type: Object }) accessor bridge: ErpBridge | undefined = undefined;
  @property({ type: Boolean }) accessor loading = false;
  @property({ type: String }) accessor loadingLabel = 'Loading ERPNext surface…';
  @property({ type: String }) accessor errorText = '';
  @property({ type: String }) accessor summaryTitle = '';

  @state() private activeSurface: SurfaceModel<WebComponentImplementation> | undefined = undefined;
  @state() private renderError = '';

  private processor: MessageProcessor<WebComponentImplementation> | undefined;

  static override styles = [
    espressoBaseStyles,
    css`
      :host {
        display: block;
        width: 100%;
      }

      .host-shell {
        display: flex;
        flex-direction: column;
        gap: 12px;
        padding: 12px;
        max-width: 1080px;
        margin: 0 auto;
      }

      .host-toolbar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 8px;
      }

      .host-actions {
        display: flex;
        gap: 8px;
        flex-wrap: wrap;
      }

      .loading-card {
        display: flex;
        align-items: center;
        gap: 10px;
      }

      .spinner {
        width: 16px;
        height: 16px;
        border-radius: 50%;
        border: 2px solid var(--a2f-border-primary, #d4d4d1);
        border-top-color: var(--a2f-text-primary, #171717);
        animation: a2f-spin 700ms linear infinite;
      }

      @keyframes a2f-spin {
        to {
          transform: rotate(360deg);
        }
      }
    `,
  ];

  override connectedCallback(): void {
    super.connectedCallback();
    registerErpNextComponents();
    this.ensureProcessor();
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    this.processor?.dispose();
    this.processor = undefined;
    clearErpBridges();
  }

  private ensureProcessor(): MessageProcessor<WebComponentImplementation> {
    if (!this.processor) {
      this.processor = createErpMessageProcessor((action) => {
        this.handleSurfaceAction(action);
      });
      this.processor.onSurfaceCreated((surface) => {
        this.activeSurface = surface;
        if (this.bridge) {
          setErpBridge(this.bridge, surface.id);
        }
      });
      this.processor.onSurfaceDeleted((id) => {
        setErpBridge(undefined, id);
        clearSurfaceOverrides(id);
        if (this.activeSurface?.id === id) {
          const next = this.processor?.getSurfaces().values().next().value;
          this.activeSurface = next;
        }
      });
    }
    return this.processor;
  }

  protected override willUpdate(changedProperties: PropertyValues): void {
    super.willUpdate(changedProperties);
    if (changedProperties.has('bridge')) {
      setErpBridge(this.bridge);
      if (this.activeSurface) {
        setErpBridge(this.bridge, this.activeSurface.id);
      }
    }
    if (changedProperties.has('messages')) {
      this.applyMessages(this.messages);
    }
  }

  public applyMessages(msgs: unknown[]): void {
    if (!Array.isArray(msgs) || msgs.length === 0) {
      return;
    }
    const processor = this.ensureProcessor();
    try {
      this.renderError = '';
      const cloned: unknown[] =
        typeof structuredClone === 'function'
          ? structuredClone(msgs)
          : (JSON.parse(JSON.stringify(msgs)) as unknown[]);
      for (const msg of cloned) {
        if (msg && typeof msg === 'object' && 'createSurface' in msg) {
          const cs = (msg as { createSurface?: { surfaceId?: string } }).createSurface;
          if (cs?.surfaceId && processor.getSurface(cs.surfaceId)) {
            processor.processMessages([
              { version: '1.0', deleteSurface: { surfaceId: cs.surfaceId } },
            ]);
          }
        }
      }
      processor.processMessages(cloned as Parameters<MessageProcessor['processMessages']>[0]);
      const surfaces = Array.from(processor.getSurfaces().values());
      if (surfaces.length > 0) {
        this.activeSurface = surfaces[surfaces.length - 1];
        if (this.bridge) {
          setErpBridge(this.bridge, this.activeSurface.id);
        }
      }
    } catch (err) {
      this.renderError = err instanceof Error ? err.message : 'Failed to render A2UI surface';
    }
  }

  private handleSurfaceAction(action: ActionPayload): void {
    this.dispatchEvent(
      new CustomEvent<SurfaceHostActionEventDetail>('a2f-surface-action', {
        detail: { action },
        bubbles: true,
        composed: true,
      }),
    );
  }

  private getCapabilities(): HostCapabilitiesSummary {
    return (
      this.bridge?.getCapabilities() ?? {
        serverTools: false,
        message: false,
        updateModelContext: false,
        openLinks: false,
      }
    );
  }

  private async handleAttachContext(): Promise<void> {
    if (!this.bridge?.updateModelContext || !this.activeSurface) return;
    const data = this.activeSurface.dataModel.get('/');
    await this.bridge.updateModelContext(
      `ERPNext surface (${this.activeSurface.id}) state: ${JSON.stringify(data)}`,
    );
  }

  private async handleAskAssistant(): Promise<void> {
    if (!this.bridge?.sendMessage || !this.activeSurface) return;
    await this.bridge.sendMessage(
      `Summarize the current ERPNext view (${this.activeSurface.id}) and highlight any discrepancies.`,
    );
  }

  override render() {
    const caps = this.getCapabilities();
    const showToolbar = Boolean(
      this.activeSurface && (caps.updateModelContext || caps.message),
    );
    const activeErr = this.errorText || this.renderError;

    return html`
      <div class="host-shell">
        ${showToolbar
          ? html`
              <div class="host-toolbar">
                <span class="a2f-muted a2f-mono">
                  ${this.summaryTitle || this.activeSurface?.id || 'ERPNext'}
                </span>
                <div class="host-actions">
                  ${caps.updateModelContext
                    ? html`<button
                        type="button"
                        class="a2f-btn"
                        @click=${() => void this.handleAttachContext()}
                      >
                        Attach Context
                      </button>`
                    : nothing}
                  ${caps.message
                    ? html`<button
                        type="button"
                        class="a2f-btn"
                        @click=${() => void this.handleAskAssistant()}
                      >
                        Ask Assistant
                      </button>`
                    : nothing}
                </div>
              </div>
            `
          : nothing}

        ${this.loading
          ? html`
              <div class="a2f-card loading-card" role="status">
                <span class="spinner" aria-hidden="true"></span>
                <span>${this.loadingLabel}</span>
              </div>
            `
          : nothing}

        ${activeErr
          ? html`
              <div class="a2f-card" role="alert" style="border-color: var(--a2f-border-danger, #fca5a5);">
                <strong>Surface Error:</strong> ${activeErr}
              </div>
            `
          : nothing}

        ${this.activeSurface
          ? html`<a2ui-surface .surface=${this.activeSurface}></a2ui-surface>`
          : !this.loading && !activeErr
            ? html`
                <div class="a2f-card a2f-muted" role="status">
                  Waiting for ERPNext tool payload…
                </div>
              `
            : nothing}
      </div>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'a2f-surface-host': A2fSurfaceHost;
  }
}
