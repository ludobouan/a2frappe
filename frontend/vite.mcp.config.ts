import { resolve } from 'node:path';
import { defineConfig, type Plugin } from 'vite';
import { viteSingleFile } from 'vite-plugin-singlefile';

function renameIndexToSurface(): Plugin {
  return {
    name: 'a2frappe-rename-surface-html',
    enforce: 'post',
    generateBundle(_options, bundle) {
      if ('index.html' in bundle) {
        const asset = bundle['index.html'];
        asset.fileName = 'surface.html';
        bundle['surface.html'] = asset;
        delete bundle['index.html'];
      }
    },
  };
}

export default defineConfig({
  plugins: [viteSingleFile(), renameIndexToSurface()],
  build: {
    target: 'es2022',
    outDir: resolve(__dirname, '../a2frappe/public/mcp_app'),
    emptyOutDir: true,
    cssCodeSplit: false,
    assetsInlineLimit: 100_000_000,
    rollupOptions: {
      input: resolve(__dirname, 'index.html'),
    },
  },
});
