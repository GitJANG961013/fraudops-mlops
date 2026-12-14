import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
// No API keys are injected here. The upstream must authenticate and authorize sessions.
export default defineConfig({ plugins: [react()], server: { host: 'localhost', port: 5173, strictPort: true, proxy: { '/api': { target: process.env.FRAUDOPS_API_ORIGIN || 'http://127.0.0.1:8000', changeOrigin: true, rewrite: p => p.replace(/^\/api/, '') } } } });
