import { defineConfig, devices } from '@playwright/test'

// Two projects (scripts/ci/e2e.sh):
// - static: the built interface served alone by `vite preview` with the console's CSP, every /api/v1 call
//   answered by the test (e2e/support/static.js);
// - real: the console started by e2e.sh over HTTPS (CONSOLE_E2E_URL, self-signed certificate) with its fake
//   instances, for the specs of REAL_SPECS; absent when no console runs.
const PORT = Number(process.env.CONSOLE_E2E_PORT || 4173)
const REAL_URL = process.env.CONSOLE_E2E_URL || ''
const REAL_SPECS = /(^|[\\/])(auth|account|admin|audit|enroll|shots-auth|shots-admin|shots-audit|shots-enroll)\.spec\.js$/
const executablePath = process.env.CONSOLE_E2E_CHROMIUM || undefined
const browser = { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } }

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
  projects: [
    { name: 'static', testIgnore: REAL_SPECS, use: browser },
    // a password costs a real hash there (600 000 iterations): answers take seconds while tests run side by side
    ...(REAL_URL ? [{ name: 'real', testMatch: REAL_SPECS, timeout: 60000, expect: { timeout: 20000 }, use: { ...browser, baseURL: REAL_URL, ignoreHTTPSErrors: true } }] : []),
  ],
  webServer: {
    command: `npx vite preview --host 127.0.0.1 --port ${PORT} --strictPort`,
    url: `http://127.0.0.1:${PORT}`,
    reuseExistingServer: !process.env.CI,
    timeout: 60000,
  },
})
