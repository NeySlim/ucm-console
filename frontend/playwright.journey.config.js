import { defineConfig } from '@playwright/test'

// The journey of e2e/journey, run by scripts/ci/bench.sh in a container of the bench's network: one worker, one
// browser context, the console and the instances named by the environment. No web server, no other project.
const executablePath = process.env.CONSOLE_E2E_CHROMIUM || undefined

export default defineConfig({
  testDir: './e2e/journey',
  testMatch: /journey\.spec\.js$/,
  outputDir: process.env.JOURNEY_OUTPUT || './test-results',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 900000,
  expect: { timeout: 30000 },
  reporter: [['list']],
  // an action that never finds its target fails after 30 s, not after the test's fifteen minutes
  use: { trace: 'off', actionTimeout: 30000, launchOptions: executablePath ? { executablePath } : {} },
})
