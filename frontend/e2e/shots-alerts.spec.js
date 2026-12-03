import path from 'node:path'
import { expect, test } from '@playwright/test'
import { GRID, shootGrid, shotName } from './support/shots.js'
import { totpState } from './support/fleet.js'
import { freshAddress } from './support/real.js'

// The alerts zone against the simulated fleet, in the six combinations of the grid: the page on its "Open" filter
// (alerts-*, the mockup's name) and on "All, 30 days" (alerts-all-*). An administrator sees the whole fleet.
test.describe.configure({ mode: 'serial' })

let state
const prepare = async (context) => {
  await context.addCookies(state.cookies)
  await context.setExtraHTTPHeaders({ 'X-Forwarded-For': freshAddress() })
}
// the date zone: the top bar (freshness of the collector) and the foot of the rail (its last round)
const mask = (page) => [page.locator('header.top'), page.locator('.rail-foot')]
const ready = (page) => expect(page.locator('[data-card="alerts"] .tbl tbody tr').first()).toBeVisible()

test.beforeAll(async ({ baseURL }) => {
  state = await totpState(baseURL, 'admin')
})

test('alerts page, open and all', async ({ browser }, testInfo) => {
  test.setTimeout(300000)
  for (const [screen, url] of [['alerts', '/alerts'], ['alerts-all', '/alerts?state=all']]) {
    const files = await shootGrid(browser, testInfo, { screen, url, prepare, ready, mask })
    expect(files.map((f) => path.basename(f))).toEqual(GRID.map((c) => shotName(screen, c)))
  }
})
