import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const FRONTEND_DIR = resolve(__dirname, '..');
const SURFACE_HTML = resolve(FRONTEND_DIR, '../a2frappe/public/mcp_app/surface.html');
const DESK_BUNDLE = resolve(FRONTEND_DIR, '../a2frappe/public/dist/a2frappe-ui.es.js');
const SRC_DIR = resolve(FRONTEND_DIR, 'src');

function walkFiles(dir: string): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      out.push(...walkFiles(full));
    } else if (full.endsWith('.ts') || full.endsWith('.css')) {
      out.push(full);
    }
  }
  return out;
}

describe('Bundle CSP, Size & Storage Hygiene Checks', () => {
  it('builds single-file surface.html under 10 MiB with zero external CDN/resource URLs', () => {
    expect(existsSync(SURFACE_HTML)).toBe(true);
    const stats = statSync(SURFACE_HTML);
    expect(stats.size).toBeGreaterThan(10_000);
    expect(stats.size).toBeLessThan(10 * 1024 * 1024);

    const html = readFileSync(SURFACE_HTML, 'utf8');
    // Must not reference external scripts, stylesheets, @imports, or http(s) media tags
    expect(html).not.toMatch(/<script[^>]+src\s*=/i);
    expect(html).not.toMatch(/<link[^>]+href\s*=\s*["']?https?:/i);
    expect(html).not.toMatch(/@import\s+(url\()?["']?https?:/i);
    expect(html).toContain('a2f-surface-host');
    expect(html).toContain('a2f-erp-action-bar');
  });

  it('builds reusable Frappe Desk ES module bundle', () => {
    expect(existsSync(DESK_BUNDLE)).toBe(true);
    const code = readFileSync(DESK_BUNDLE, 'utf8');
    expect(code).toContain('A2fSurfaceHost');
    expect(code).toContain('erpnextCatalog');
  });

  it('never relies on localStorage, sessionStorage, IndexedDB, cookies, or ui/resource-teardown in src/', () => {
    for (const file of walkFiles(SRC_DIR)) {
      const content = readFileSync(file, 'utf8');
      expect(content, `${file} uses localStorage`).not.toMatch(/\blocalStorage\b/);
      expect(content, `${file} uses sessionStorage`).not.toMatch(/\bsessionStorage\b/);
      expect(content, `${file} uses indexedDB`).not.toMatch(/\bindexedDB\b/);
      expect(content, `${file} uses document.cookie`).not.toMatch(/document\.cookie/);
      expect(content, `${file} uses onteardown`).not.toMatch(/\bonteardown\b/);
      expect(content, `${file} uses ui/resource-teardown`).not.toMatch(/ui\/resource-teardown/);
    }
  });
});
