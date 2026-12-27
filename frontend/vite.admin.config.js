import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Separate build served by Django staticfiles. The storefront never imports this entry.
export default defineConfig({
  plugins: [react()],
  // Order assets come from the authenticated snapshot, not the storefront's public directory.
  publicDir: false,
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    outDir: '../backend/apps/orders/static/orders/viewer',
    emptyOutDir: true,
    lib: {
      entry: 'src/components/viewer/OrderViewer.jsx',
      formats: ['es'],
      fileName: () => 'viewer.js',
    },
    rollupOptions: { output: { inlineDynamicImports: true } },
  },
});
