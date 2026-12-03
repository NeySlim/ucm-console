import path from 'node:path'
import { expect, test } from '@playwright/test'
import { GRID, contextFor, noHorizontalOverflow, shootGrid, shotDir, shotName, watchErrors } from './support/shots.js'
import { fleet, totpState } from './support/fleet.js'
import { freshAddress } from './support/real.js'

// The reports zone against the simulated fleet, at rest: the page with the preview of Fleet posture in the six
// combinations of the grid (reports-*, the mockup's name), then the previews of the four other reports in Atelier
// light (fr). An administrator with client:a chosen in the rail, as the mockup shows; the month under way, which
// the collector measured. The date zone (top bar, foot of the rail) is painted over.
test.describe.configure({ mode: 'serial' })

let state
let month
const OTHERS = ['expiry_forecast', 'backup_evidence', 'release_currency', 'console_activity']
const mask = (page) => [page.locator('header.top'), page.locator('.rail-foot')]

const prepare = async (context) => {
  await context.addCookies(state.cookies)
  await context.setExtraHTTPHeaders({ 'X-Forwarded-For': freshAddress() })
  await context.addInitScript((key) => {
    try {
      localStorage.setItem(key, JSON.stringify({ kind: 'label', label: 'client:a' }))
    } catch {
      // the page then shows the whole fleet
    }
  }, `ucm-console-scope:${fleet().accounts.admin.username}`)
}
const ready = async (page) => {
  const doc = page.locator('[data-card="preview"] .doc')
  await expect(doc.locator('[data-line="scope"]')).toContainText('client:a')
  await expect(doc.locator('tr').first()).toBeVisible()
}

test.beforeAll(async ({ baseURL }) => {
  state = await totpState(baseURL, 'admin')
  const now = new Date()
  month = `${now.getUTCFullYear()}-${String(now.getUTCMonth() + 1).padStart(2, '0')}`
})

test('reports page with the fleet posture preview, six combinations', async ({ browser }, testInfo) => {
  test.setTimeout(300000)
  const files = await shootGrid(browser, testInfo, { screen: 'reports', url: `/reports?kind=fleet_posture&period=${month}`, prepare, ready, mask })
  expect(files.map((f) => path.basename(f))).toEqual(GRID.map((c) => shotName('reports', c)))
})

test('previews of the four other reports, Atelier light (fr)', async ({ browser }, testInfo) => {
  test.setTimeout(300000)
  const c = GRID.find((g) => g.theme === 'atelier' && g.mode === 'light' && g.lang === 'fr' && !g.phone)
  for (const nature of OTHERS) {
    const name = shotName(`reports-${nature}`, c)
    const context = await contextFor(browser, c)
    await prepare(context)
    const page = await context.newPage()
    const errors = watchErrors(page)
    await page.goto(`/reports?kind=${nature}&period=${month}`)
    await ready(page)
    await expect(page.getByRole('heading', { level: 1, name: 'Rapports' })).toBeVisible()
    await page.evaluate(() => document.fonts.ready)
    await noHorizontalOverflow(page, name)
    await page.screenshot({ path: path.join(shotDir(testInfo), name), fullPage: true, animations: 'disabled', caret: 'hide', mask: mask(page) })
    expect(errors, `${name}: console errors`).toEqual([])
    await context.close()
  }
})
