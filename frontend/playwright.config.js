import { defineConfig, devices } from '@playwright/test'

// Three projects (scripts/ci/e2e.sh):
// - static: the built interface served alone by `vite preview` with the console's CSP, every /api/v1 call
//   answered by the test (e2e/support/static.js);
// - real: the console started by e2e.sh over HTTPS (CONSOLE_E2E_URL, self-signed certificate) with its fake
//   instances, for the specs of REAL_SPECS; absent when no console runs;
// - fleet: a console of its own in front of the simulated fleet (e2e/fleet), for the specs of FLEET_SPECS; modes
//   `fleet` and `all` (which starts it after the other projects);
// - fleet-at-rest: the captures taken on the fleet as enroll.py left it (REST_SPECS), before any fleet spec acknowledges
//   an alert or changes an instance;
// - the journey (e2e/journey) has a configuration of its own, playwright.journey.config.js, and no project here;
// - fleet-grid: the common grid compared run against run (GRID_SPECS), after every fleet spec: those change the
//   fleet for a while (a stopped instance, a backup off), and the grid is taken on the fleet at rest.
const PORT = Number(process.env.CONSOLE_E2E_PORT || 4173)
const REAL_URL = process.env.CONSOLE_E2E_URL || ''
const REAL_SPECS = /(^|[\\/])(auth|account|admin|audit|enroll|shots-auth|shots-admin|shots-audit|shots-enroll)\.spec\.js$/
const GRID_SPECS = /(^|[\\/])shots-grid\.spec\.js$/
const REST_SPECS = /(^|[\\/])(shots-alerts|shots-overview|shots-reports)\.spec\.js$/
const FLEET_SPECS = /(^|[\\/])(fleet|overview|instances|shots-instances|posture-views|objectives|shots-posture|alerts|reports)\.spec\.js$/
const JOURNEY = /(^|[\\/])journey[\\/]/
const FLEET = process.env.CONSOLE_E2E_FLEET ? REAL_URL : ''
const executablePath = process.env.CONSOLE_E2E_CHROMIUM || undefined
// one raster thread, no GPU: the same pixels at every run (the grid's files are compared by hash)
const steady = ['--disable-gpu', '--num-raster-threads=1', '--force-color-profile=srgb', '--disable-partial-raster', '--disable-skia-runtime-opts', '--disable-lcd-text']
const browser = { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } }
const fleetProject = { timeout: 180000, expect: { timeout: 20000 }, use: { ...browser, baseURL: FLEET, ignoreHTTPSErrors: true, launchOptions: { args: steady, ...(executablePath ? { executablePath } : {}) } } }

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
    { name: 'static', testIgnore: [REAL_SPECS, FLEET_SPECS, GRID_SPECS, REST_SPECS, JOURNEY], use: browser },
    // a password costs a real hash there (600 000 iterations): answers take seconds while tests run side by side
    ...(REAL_URL ? [{ name: 'real', testMatch: REAL_SPECS, testIgnore: [FLEET_SPECS, GRID_SPECS, REST_SPECS], timeout: 60000, expect: { timeout: 20000 }, use: { ...browser, baseURL: REAL_URL, ignoreHTTPSErrors: true } }] : []),
    ...(FLEET ? [
      { name: 'fleet-at-rest', testMatch: REST_SPECS, ...fleetProject },
      { name: 'fleet', testMatch: FLEET_SPECS, dependencies: ['fleet-at-rest'], ...fleetProject },
      { name: 'fleet-grid', testMatch: GRID_SPECS, dependencies: ['fleet'], ...fleetProject },
    ] : []),
  ],
  webServer: {
    command: `npx vite preview --host 127.0.0.1 --port ${PORT} --strictPort`,
    url: `http://127.0.0.1:${PORT}`,
    reuseExistingServer: !process.env.CI,
    timeout: 60000,
  },
})
