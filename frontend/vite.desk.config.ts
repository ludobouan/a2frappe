import { resolve } from 'node:path';
import { defineConfig } from 'vite';

export default defineConfig({
  build: {
    target: 'es2022',
    outDir: resolve(__dirname, '../a2frappe/public/dist'),
    emptyOutDir: true,
    cssCodeSplit: false,
    lib: {
      entry: resolve(__dirname, 'src/desk.ts'),
      name: 'A2FrappeUI',
      formats: ['es'],
      fileName: () => 'a2frappe-ui.es.js',
    },
  },
});
