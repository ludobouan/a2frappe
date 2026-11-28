import { css } from 'lit';

/**
 * Shared Frappe Espresso stylesheet for Shadow-DOM Lit components.
 * Consumes --a2f-* tokens mapped onto SEP-1865 host CSS variables.
 */
export const espressoBaseStyles = css`
  :host {
    display: block;
    box-sizing: border-box;
    color: var(--a2f-text-primary, #171717);
    font-family: var(--a2f-font-sans, system-ui, -apple-system, sans-serif);
    font-size: 0.875rem;
    line-height: 1.45;
  }

  *,
  *::before,
  *::after {
    box-sizing: border-box;
  }

  .a2f-card {
    background: var(--a2f-bg-primary, #ffffff);
    border: 1px solid var(--a2f-border-secondary, #e5e5e2);
    border-radius: var(--a2f-radius-lg, 10px);
    padding: var(--a2f-space-4, 16px);
  }

  .a2f-card-subtle {
    background: var(--a2f-bg-secondary, #f8f8f7);
    border: 1px solid var(--a2f-border-secondary, #e5e5e2);
    border-radius: var(--a2f-radius-md, 8px);
    padding: var(--a2f-space-3, 12px);
  }

  .a2f-heading {
    margin: 0;
    font-size: 0.9375rem;
    font-weight: 600;
    color: var(--a2f-text-primary, #171717);
    line-height: 1.3;
  }

  .a2f-muted {
    color: var(--a2f-text-secondary, #525252);
    font-size: 0.8125rem;
  }

  .a2f-num {
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
  }

  .a2f-mono {
    font-family: var(--a2f-font-mono, monospace);
    font-size: 0.8125rem;
  }

  .a2f-badge {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 2px 8px;
    border-radius: var(--a2f-radius-pill, 999px);
    font-size: 0.75rem;
    font-weight: 500;
    line-height: 1.35;
    border: 1px solid var(--a2f-border-secondary, #e5e5e2);
    background: var(--a2f-bg-secondary, #f8f8f7);
    color: var(--a2f-text-secondary, #525252);
    white-space: nowrap;
  }

  .a2f-badge--info {
    background: var(--a2f-bg-info, #eff6ff);
    color: var(--a2f-text-info, #1d4ed8);
    border-color: var(--a2f-border-info, #93c5fd);
  }

  .a2f-badge--success {
    background: var(--a2f-bg-success, #ecfdf3);
    color: var(--a2f-text-success, #15803d);
    border-color: var(--a2f-border-success, #86efac);
  }

  .a2f-badge--warning {
    background: var(--a2f-bg-warning, #fffbeb);
    color: var(--a2f-text-warning, #a16207);
    border-color: var(--a2f-border-warning, #fcd34d);
  }

  .a2f-badge--danger {
    background: var(--a2f-bg-danger, #fef2f2);
    color: var(--a2f-text-danger, #b91c1c);
    border-color: var(--a2f-border-danger, #fca5a5);
  }

  .a2f-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    min-height: 32px;
    padding: 6px 12px;
    border-radius: var(--a2f-radius-sm, 6px);
    border: 1px solid var(--a2f-border-primary, #d4d4d1);
    background: var(--a2f-bg-primary, #ffffff);
    color: var(--a2f-text-primary, #171717);
    font: inherit;
    font-size: 0.8125rem;
    font-weight: 500;
    cursor: pointer;
    transition: background-color 120ms ease, border-color 120ms ease, opacity 120ms ease;
  }

  .a2f-btn:hover:not(:disabled) {
    background: var(--a2f-bg-tertiary, #f1f0ee);
  }

  .a2f-btn--primary {
    background: var(--a2f-bg-inverse, #171717);
    color: var(--a2f-text-inverse, #ffffff);
    border-color: var(--a2f-bg-inverse, #171717);
  }

  .a2f-btn--primary:hover:not(:disabled) {
    opacity: 0.9;
    background: var(--a2f-bg-inverse, #171717);
  }

  .a2f-btn--danger {
    background: var(--a2f-text-danger, #b91c1c);
    color: #ffffff;
    border-color: var(--a2f-text-danger, #b91c1c);
  }

  .a2f-btn--danger:hover:not(:disabled) {
    opacity: 0.9;
  }

  .a2f-btn--ghost {
    background: transparent;
    border-color: transparent;
    color: var(--a2f-text-secondary, #525252);
  }

  .a2f-btn--ghost:hover:not(:disabled) {
    background: var(--a2f-bg-tertiary, #f1f0ee);
    color: var(--a2f-text-primary, #171717);
  }

  .a2f-btn:disabled {
    opacity: 0.55;
    cursor: not-allowed;
  }

  .a2f-input,
  .a2f-select,
  .a2f-textarea {
    width: 100%;
    min-height: 34px;
    padding: 6px 10px;
    border-radius: var(--a2f-radius-sm, 6px);
    border: 1px solid var(--a2f-border-primary, #d4d4d1);
    background: var(--a2f-bg-primary, #ffffff);
    color: var(--a2f-text-primary, #171717);
    font: inherit;
    font-size: 0.875rem;
  }

  .a2f-input:read-only,
  .a2f-input:disabled,
  .a2f-select:disabled,
  .a2f-textarea:read-only,
  .a2f-textarea:disabled {
    background: var(--a2f-bg-disabled, #ecebe9);
    color: var(--a2f-text-secondary, #525252);
  }

  :where(button, input, select, textarea, [tabindex]):focus-visible {
    outline: 2px solid var(--a2f-ring-primary, #2563eb);
    outline-offset: 2px;
  }

  .a2f-table-wrapper {
    overflow: auto;
    max-inline-size: 100%;
    border: 1px solid var(--a2f-border-secondary, #e5e5e2);
    border-radius: var(--a2f-radius-md, 8px);
    background: var(--a2f-bg-primary, #ffffff);
    container-type: inline-size;
  }

  table.a2f-table {
    width: 100%;
    border-collapse: separate;
    border-spacing: 0;
    font-size: 0.8125rem;
  }

  table.a2f-table caption {
    text-align: start;
    padding: 10px 12px 6px;
    font-weight: 600;
    color: var(--a2f-text-primary, #171717);
  }

  table.a2f-table thead th {
    position: sticky;
    inset-block-start: 0;
    z-index: 1;
    background: var(--a2f-bg-secondary, #f8f8f7);
    color: var(--a2f-text-secondary, #525252);
    font-weight: 600;
    text-align: start;
    padding: 8px 10px;
    border-bottom: 1px solid var(--a2f-border-primary, #d4d4d1);
    white-space: nowrap;
  }

  table.a2f-table thead th:has(> button) {
    padding: 0;
  }

  table.a2f-table tbody td,
  table.a2f-table tbody th,
  table.a2f-table tfoot td,
  table.a2f-table tfoot th {
    padding: 8px 10px;
    border-bottom: 1px solid var(--a2f-border-secondary, #e5e5e2);
    vertical-align: middle;
  }

  table.a2f-table tbody tr:last-child td,
  table.a2f-table tbody tr:last-child th {
    border-bottom: none;
  }

  .a2f-visually-hidden:where(:not(:focus-within, :active)) {
    position: absolute !important;
    clip-path: inset(50%) !important;
    overflow: hidden !important;
    width: 1px !important;
    height: 1px !important;
    margin: -1px !important;
    padding: 0 !important;
    border: 0 !important;
    white-space: nowrap !important;
  }

  @media (prefers-reduced-motion: reduce) {
    *,
    *::before,
    *::after {
      transition-duration: 0.01ms !important;
      animation-duration: 0.01ms !important;
    }
  }
`;
