import { expect, test } from '@playwright/test'
import { GRID, alertsCount, shootGrid } from './support/shots.js'
import { shootSome } from './support/admin.js'
import { totpState } from './support/fleet.js'
import { freshAddress } from './support/real.js'

// The posture zone against the simulated fleet: the three fleet views in the six combinations of the grid, and
// the backup objectives in Atelier dark (en) and Atelier light (fr). Screens are found by structure, not by words.
test.describe.configure({ mode: 'serial' })

let state
const prepare = async (context) => {
  await context.addCookies(state.cookies)
  await context.setExtraHTTPHeaders({ 'X-Forwarded-For': freshAddress() })
}
// the date zone: the top bar (freshness of the collector) and the foot of the rail (its last round)
const mask = (page) => [page.locator('header.top'), page.locator('.rail-foot'), alertsCount(page)]
const rows = (count) => (page) => expect(page.locator('.tbl tbody tr')).toHaveCount(count)

test.beforeAll(async ({ baseURL }) => {
  state = await totpState(baseURL, 'admin')
})

test('fleet views', async ({ browser }, testInfo) => {
  test.setTimeout(300000)
  const views = [
    ['expiry', '/expiry?horizon=365', (page) => expect(page.locator('.tbl tbody tr').first()).toBeVisible()],
    ['backups', '/backups', rows(12)],
    ['versions', '/versions', rows(12)],
  ]
  for (const [screen, url, ready] of views) {
    const files = await shootGrid(browser, testInfo, { screen, url, prepare, ready, mask })
    expect(files).toHaveLength(GRID.length)
  }
})

test('backup objectives', async ({ browser }, testInfo) => {
  test.setTimeout(120000)
  const files = await shootSome(browser, testInfo, GRID.slice(0, 2), {
    screen: 'admin-objectives',
    url: '/admin/objectives',
    prepare,
    ready: (page) => expect(page.getByRole('spinbutton').first()).toBeVisible(),
    mask: (page) => [alertsCount(page)],
  })
  expect(files).toHaveLength(2)
})
