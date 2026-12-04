import path from 'node:path'
import { expect, test } from '@playwright/test'
import { alertsCount, contextFor, GRID, noHorizontalOverflow, shootGrid, shotDir, shotName, watchErrors } from './support/shots.js'
import { fleet, fleetData, totpState } from './support/fleet.js'
import { freshAddress } from './support/real.js'

// The screens of the instances zone on the real console in front of the simulated fleet: the list grouped by
// environment and the page of an instance in order in the six combinations of the grid; the other groupings and
// the pages of a cluster with a late node, of a changed certificate and of an unreachable instance in Atelier
// dark (en) and Atelier light (fr). Everything is found by structure, never by its words.

const PAIR = GRID.filter((c) => !c.phone && c.theme === 'atelier')
let state
const mask = (page) => [alertsCount(page)]

async function prepare(context) {
  await context.addCookies(state.cookies)
  await context.setExtraHTTPHeaders({ 'X-Forwarded-For': freshAddress() })
}

/** Like shootGrid, on some combinations of the grid only. */
async function shootSome(browser, testInfo, combos, { screen, url, ready }) {
  const files = []
  for (const c of combos) {
    const name = shotName(screen, c)
    const context = await contextFor(browser, c)
    await prepare(context)
    const page = await context.newPage()
    const errors = watchErrors(page)
    await page.goto(url)
    await ready(page)
    await page.evaluate(() => document.fonts.ready)
    await noHorizontalOverflow(page, name)
    const file = path.join(shotDir(testInfo), name)
    await page.screenshot({ path: file, fullPage: true, animations: 'disabled', caret: 'hide', mask: [alertsCount(page)] })
    expect(errors, `${name}: console errors`).toEqual([])
    files.push(file)
    await context.close()
  }
  return files
}

const UP = fleetData().instances.filter((e) => e.expected_state === 'up').length
// another spec stops one instance for a while: the list refreshes itself until all are back in their states
async function listReady(page) {
  await expect(page.locator('[data-instance]')).toHaveCount(12)
  await expect(page.locator('tbody [data-state="up"]')).toHaveCount(UP, { timeout: 120000 })
}

/** The page of an instance once its state is `expected` (another spec may stop one instance for a while). */
const instanceReady = (expected) => async (page) => {
  await expect(async () => {
    await page.reload()
    await expect(page.locator('h1 [data-state]')).toHaveAttribute('data-state', expected, { timeout: 2000 })
    // an instance in order is captured once its last poll was answered: no band of kept values
    if (expected === 'up') await expect(page.locator('[data-banner]')).toHaveCount(0, { timeout: 2000 })
  }).toPass({ timeout: 150000 })
  await expect(page.locator('[data-card="history"]')).toBeVisible()
}

// one administrator session for the whole file: the buttons of every role show, one backup code is spent
test.beforeEach(async ({ baseURL }) => {
  state ??= await totpState(baseURL, 'admin')
})

test('instances list, three groupings', async ({ browser }, testInfo) => {
  test.setTimeout(300000)
  await shootGrid(browser, testInfo, { screen: 'instances', url: '/instances', prepare, ready: listReady, mask })
  await shootSome(browser, testInfo, PAIR, { screen: 'instances-client', url: '/instances?group=client', ready: listReady })
  await shootSome(browser, testInfo, PAIR, { screen: 'instances-flat', url: '/instances?group=flat', ready: listReady })
})

test('instance in order', async ({ browser }, testInfo) => {
  test.setTimeout(600000)
  await shootGrid(browser, testInfo, { screen: 'instance-branch', url: `/instances/${fleet().ids.branch}`, prepare, ready: instanceReady('up'), mask })
})

test('cluster with a late node, changed certificate, unreachable instance', async ({ browser }, testInfo) => {
  test.setTimeout(600000)
  const { ids } = fleet()
  await shootSome(browser, testInfo, PAIR, { screen: 'instance-lab', url: `/instances/${ids.lab}`, ready: instanceReady('degraded') })
  await shootSome(browser, testInfo, PAIR, { screen: 'instance-cla', url: `/instances/${ids.cla}`, ready: instanceReady('tls_mismatch') })
  await shootSome(browser, testInfo, PAIR, { screen: 'instance-edge', url: `/instances/${ids.edge}`, ready: instanceReady('down') })
})
