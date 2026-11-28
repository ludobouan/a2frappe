import { A2uiLitElement } from '@a2ui/lit';
import type { ComponentApi, InferredComponentApiSchemaType, ResolveA2uiProps } from '@a2ui/web_core';
import type { PropertyValues } from 'lit';
import { getErpBridge, type ErpBridge } from '../catalog/erp-bridge.js';

export interface ErpActionDetail {
  name: string;
  surfaceId?: string;
  sourceComponentId?: string;
  context: Record<string, unknown>;
}

/**
 * Shared base class for all 12 Frappe Espresso Smart ERP components.
 *
 * Bridges A2UI reactive controller props, standalone fallback props,
 * surface action dispatch, host tool bridge access, and ARIA attributes.
 */
export abstract class ErpBaseElement<
  Api extends ComponentApi = ComponentApi,
  Props = ResolveA2uiProps<InferredComponentApiSchemaType<Api>>,
> extends A2uiLitElement<Api, Props> {
  /** Optional direct props when instantiated outside an A2UI SurfaceModel (e.g. Desk or tests). */
  standaloneProps?: Partial<Props>;

  protected get resolvedProps(): Partial<Props> | undefined {
    return (this.controller?.props as Partial<Props> | undefined) ?? this.standaloneProps;
  }

  protected get surfaceId(): string | undefined {
    return this.context?.dataContext?.surface?.id ?? this.node?.context?.dataContext?.surface?.id;
  }

  protected get componentId(): string {
    return this.context?.componentModel?.id ?? this.node?.componentId ?? this.id ?? this.tagName.toLowerCase();
  }

  protected get bridge(): ErpBridge | undefined {
    return getErpBridge(this.surfaceId);
  }

  /**
   * Reads the entire current surface DataModel if available (used by ErpActionBar
   * to collect user-edited overrides before invoking a2f_commit_action).
   */
  protected getSurfaceDataModel(): Record<string, unknown> {
    const surface = this.context?.dataContext?.surface ?? this.node?.context?.dataContext?.surface;
    const raw = surface?.dataModel?.get('/');
    if (raw && typeof raw === 'object' && !Array.isArray(raw)) {
      return raw as Record<string, unknown>;
    }
    return {};
  }

  /**
   * Dispatches an A2UI surface action (received by MessageProcessor actionHandler)
   * and a composed CustomEvent ('a2f-action') for standalone/Desk listeners.
   */
  protected async dispatchErpAction(
    name: string,
    context: Record<string, unknown> = {},
  ): Promise<void> {
    const surface = this.context?.dataContext?.surface ?? this.node?.context?.dataContext?.surface;
    if (surface) {
      await surface.dispatchAction({ event: { name, context } }, this.componentId);
    }
    this.dispatchEvent(
      new CustomEvent<ErpActionDetail>('a2f-action', {
        detail: {
          name,
          surfaceId: this.surfaceId,
          sourceComponentId: this.componentId,
          context,
        },
        bubbles: true,
        composed: true,
      }),
    );
  }

  protected updated(changedProperties: PropertyValues): void {
    super.updated(changedProperties);
    const props = this.resolvedProps as { accessibility?: Record<string, unknown> } | undefined;
    const a11y = props?.accessibility;
    if (!a11y) {
      return;
    }
    this.syncAriaAttr('aria-label', a11y.label);
    this.syncAriaAttr('aria-description', a11y.description);
    this.syncAriaAttr('aria-live', a11y.live);
    if (typeof a11y.hidden === 'boolean') {
      this.setAttribute('aria-hidden', String(a11y.hidden));
    }
  }

  private syncAriaAttr(attr: string, value: unknown): void {
    if (value !== undefined && value !== null && value !== '') {
      this.setAttribute(attr, String(value));
    } else {
      this.removeAttribute(attr);
    }
  }
}

export function isSafeHttpUrl(url: string | undefined | null): boolean {
  if (!url) return false;
  try {
    const parsed = new URL(url, 'https://a2frappe.local');
    return parsed.protocol === 'http:' || parsed.protocol === 'https:';
  } catch {
    return false;
  }
}

export function formatErpNumber(
  value: unknown,
  options?: { currency?: string; decimals?: number },
): string {
  const num = typeof value === 'number' ? value : Number(value);
  if (Number.isNaN(num)) {
    return value == null ? '' : String(value);
  }
  if (options?.currency) {
    try {
      return new Intl.NumberFormat(undefined, {
        style: 'currency',
        currency: options.currency,
        minimumFractionDigits: options.decimals ?? 2,
        maximumFractionDigits: options.decimals ?? 2,
      }).format(num);
    } catch {
      return `${options.currency} ${num.toFixed(options.decimals ?? 2)}`;
    }
  }
  return new Intl.NumberFormat(undefined, {
    minimumFractionDigits: options?.decimals ?? 0,
    maximumFractionDigits: options?.decimals ?? 2,
  }).format(num);
}

export function normalizeArrayProp<T>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : [];
}

export function normalizeRecordProp(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}
