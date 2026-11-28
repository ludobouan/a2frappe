import './styles/espresso-tokens.css';
import { applyDocumentTheme } from '@modelcontextprotocol/ext-apps/app-with-deps';
import './surface-host.js';
import type { A2fSurfaceHost } from './surface-host.js';
import {
  createMockErpBridge,
  documentInboxMessages,
  mfgBackflushMessages,
  workspaceShowcaseMessages,
} from './mocks/workflows.js';

const root = document.getElementById('playground');
if (root) {
  let theme: 'light' | 'dark' = 'light';
  applyDocumentTheme(theme);

  const bar = document.createElement('div');
  bar.style.cssText =
    'display:flex;gap:8px;flex-wrap:wrap;align-items:center;padding:12px 16px;border-bottom:1px solid var(--a2f-border-secondary);background:var(--a2f-bg-secondary);';

  const title = document.createElement('strong');
  title.textContent = 'a2frappe Espresso Playground';
  bar.appendChild(title);

  const host = document.createElement('a2f-surface-host') as A2fSurfaceHost;
  host.bridge = createMockErpBridge();
  host.messages = documentInboxMessages;

  const scenarios: Array<{ label: string; msgs: unknown[] }> = [
    { label: '1. Document Inbox (PO Reconciliation)', msgs: documentInboxMessages },
    { label: '2. Manufacturing BOM Backflush', msgs: mfgBackflushMessages },
    { label: '3. Workspace + Kanban + Timeline', msgs: workspaceShowcaseMessages },
  ];

  for (const sc of scenarios) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.textContent = sc.label;
    btn.style.cssText =
      'padding:6px 10px;border-radius:6px;border:1px solid var(--a2f-border-primary);background:var(--a2f-bg-primary);color:var(--a2f-text-primary);cursor:pointer;';
    btn.addEventListener('click', () => {
      host.messages = sc.msgs;
    });
    bar.appendChild(btn);
  }

  const themeBtn = document.createElement('button');
  themeBtn.type = 'button';
  themeBtn.textContent = 'Toggle Dark Mode';
  themeBtn.style.cssText =
    'margin-left:auto;padding:6px 10px;border-radius:6px;border:1px solid var(--a2f-border-primary);background:var(--a2f-bg-primary);color:var(--a2f-text-primary);cursor:pointer;';
  themeBtn.addEventListener('click', () => {
    theme = theme === 'light' ? 'dark' : 'light';
    applyDocumentTheme(theme);
  });
  bar.appendChild(themeBtn);

  root.replaceChildren(bar, host);
}
