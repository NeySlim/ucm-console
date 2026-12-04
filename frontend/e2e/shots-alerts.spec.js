import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, test } from '@playwright/test'
import { GRID, shootGrid, shotName } from './support/shots.js'
import { totpState } from './support/fleet.js'
import { freshAddress } from './support/real.js'

// The alerts zone against the simulated fleet, in the six combinations of the grid: the page on its "Open" filter
// (alerts-*, the mockup's name) and on "All, 30 days" (alerts-all-*), which holds the alert enroll.py closed. An
// administrator sees the whole fleet.
// Project fleet-at-rest: played before any spec acknowledges an alert or changes an instance, so that two passes,
// the page's clock stopped at one instant, give the same files.
test.describe.configure({ mode: 'serial' })

let state
const prepare = async (context) => {
  await context.addCookies(state.cookies)
  await context.setExtraHTTPHeaders({ 'X-Forwarded-For': freshAddress() })
}
// the date zone: the top bar (freshness of the collector) and the foot of the rail (its last round)
const mask = (page) => [page.locator('header.top'), page.locator('.rail-foot')]
const ready = (page) => expect(page.locator('[data-card="alerts"] .tbl tbody tr').first()).toBeVisible()
const readyAll = (page) => expect(page.locator('[data-card="alerts"] tbody [data-state="closed"]')).toHaveCount(1)
const sha = (file) => createHash('sha256').update(readFileSync(file)).digest('hex')

async function shoot(browser, testInfo, at) {
  const shots = {}
  for (const [screen, url, isReady] of [['alerts', '/alerts', ready], ['alerts-all', '/alerts?state=all', readyAll]]) {
    const files = await shootGrid(browser, testInfo, { screen, url, prepare, ready: isReady, mask, at })
    expect(files.map((f) => path.basename(f))).toEqual(GRID.map((c) => shotName(screen, c)))
    for (const f of files) shots[path.basename(f)] = sha(f)
  }
  return shots
}

test.beforeAll(async ({ baseURL }) => {
  state = await totpState(baseURL, 'admin')
})

test('alerts page, open and all, the same in two passes', async ({ browser }, testInfo) => {
  test.setTimeout(600000)
  const at = new Date()
  const first = await shoot(browser, testInfo, at)
  expect(await shoot(browser, testInfo, at)).toEqual(first)
})
