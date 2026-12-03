import { defineConfig, devices } from '@playwright/test'

// Static mode (scripts/ci/e2e.sh): the built interface served alone by `vite preview` with the console's
// CSP, every /api/v1 call answered by the test (e2e/support/static.js).
const PORT = Number(process.env.CONSOLE_E2E_PORT || 4173)
const executablePath = process.env.CONSOLE_E2E_CHROMIUM || undefined

export default defineConfig({
  testDir: './e2e',
  outputDir: './test-results',
  fullyParallel: false,
  workers: 2,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: 'retain-on-failure',
    launchOptions: executablePath ? { executablePath } : {},
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } }],
  webServer: {
    command: `npx vite preview --host 127.0.0.1 --port ${PORT} --strictPort`,
    url: `http://127.0.0.1:${PORT}`,
    reuseExistingServer: !process.env.CI,
    timeout: 60000,
  },
})
