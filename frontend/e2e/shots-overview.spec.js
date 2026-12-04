import path from 'node:path'
import { expect, test } from '@playwright/test'
import { GRID, shootGrid, shotName } from './support/shots.js'
import { totpState } from './support/fleet.js'
import { freshAddress } from './support/real.js'

// The overview, whole page, in the six combinations of the common grid, against the simulated fleet (an
// administrator, as the mockup shows the add entry); the date zone (top bar, foot of the rail) is painted over.
// Project fleet-at-rest: its causes are dated, and the fleet specs stop or change instances for a while.
test('overview in the six combinations', async ({ browser, baseURL }, testInfo) => {
  const state = await totpState(baseURL, 'admin')
  const files = await shootGrid(browser, testInfo, {
    screen: 'overview',
    url: '/overview',
    prepare: async (context) => {
      await context.addCookies(state.cookies)
      await context.setExtraHTTPHeaders({ 'X-Forwarded-For': freshAddress() })
    },
    ready: async (page) => {
      await expect(page.locator('.matrix a.nm')).toHaveCount(12)
      await expect(page.locator('.hz-dot[href]').first()).toBeVisible()
    },
    mask: (page) => [page.locator('header.top'), page.locator('.rail-foot')],
  })
  expect(files.map((f) => path.basename(f))).toEqual(GRID.map((c) => shotName('overview', c)))
})
