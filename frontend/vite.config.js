import { readFileSync } from 'node:fs'
import { defineConfig, configDefaults } from 'vitest/config'
import react from '@vitejs/plugin-react'
import path from 'path'

const pkg = JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf8'))

// The console's own Content-Security-Policy (backend/ucm_console/http.py), also sent by `vite preview`
// so that the end-to-end tests of the built interface see what a browser of the console sees.
const CSP =
  "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; " +
  "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"

export default defineConfig({
  plugins: [react()],
  cacheDir: path.resolve(__dirname, '.vite'),
  define: { __CONSOLE_VERSION__: JSON.stringify(pkg.version) },
  build: { outDir: 'dist' },
  server: {
    // `npm run dev`: the API of a console started with `python -m ucm_console serve` (self-signed HTTPS)
    proxy: { '/api': { target: process.env.CONSOLE_DEV_API || 'https://127.0.0.1:9443', changeOrigin: true, secure: false } },
  },
  preview: { headers: { 'Content-Security-Policy': CSP } },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test-setup.js'],
    exclude: [...configDefaults.exclude, 'e2e/**', 'test-results/**', 'playwright-report/**'],
  },
})
