import { createHash } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, test } from '@playwright/test'
import { GRID, shootGrid, shotName } from './support/shots.js'
import { account, fleetData } from './support/fleet.js'
import { freshAddress, signedInState } from './support/real.js'

// The common grid on the Instances screen, against the simulated fleet: the six files with the mockup's names
// under the prefix `grid-` (shots-instances.spec.js writes the instances-*.png of the zone), and two runs that
// give the same files (the date zone is painted over).

const SCREEN = 'grid-instances'
const UP = fleetData().instances.filter((e) => e.expected_state === 'up').length
const sha = (file) => createHash('sha256').update(readFileSync(file)).digest('hex')

async function grid(browser, testInfo, baseURL) {
  const state = await signedInState(baseURL, account('fleet_viewer'))
  return shootGrid(browser, testInfo, {
    screen: SCREEN,
    url: '/instances',
    prepare: async (context) => {
      await context.addCookies(state.cookies)
      await context.setExtraHTTPHeaders({ 'X-Forwarded-For': freshAddress() })
    },
    // another spec stops one instance for a while: the list refreshes itself until all are back in their states
    ready: async (page) => {
      await expect(page.locator('[data-instance]')).toHaveCount(12)
      await expect(page.locator('tbody [data-state="up"]')).toHaveCount(UP, { timeout: 120000 })
    },
    // the date zone: the top bar (freshness of the collector), the foot of the rail (its last round) and the age
    // of each instance's read
    mask: (page) => [page.locator('header.top'), page.locator('.rail-foot'), page.locator('[data-read]')],
  })
}

test('the grid produces six files per screen with the mockup names', async ({ browser, baseURL }, testInfo) => {
  const files = await grid(browser, testInfo, baseURL)
  expect(files.map((f) => path.basename(f))).toEqual(GRID.map((c) => shotName(SCREEN, c)))
  expect(files.map((f) => path.basename(f))).toEqual([
    'grid-instances-atelier-dark-en.png',
    'grid-instances-atelier-light-fr.png',
    'grid-instances-aurore-dark-fr.png',
    'grid-instances-aurore-light-en.png',
    'grid-instances-atelier-light-en-390.png',
    'grid-instances-aurore-dark-fr-390.png',
  ])
  for (const f of files) expect(existsSync(f), f).toBe(true)
})

test('two runs give identical files', async ({ browser, baseURL }, testInfo) => {
  const first = (await grid(browser, testInfo, baseURL)).map(sha)
  const second = (await grid(browser, testInfo, baseURL)).map(sha)
  expect(second).toEqual(first)
})
