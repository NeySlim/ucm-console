import { expect, test } from '@playwright/test'
import { change, fleet, fleetData, stateSession, totpState, waitRound } from './support/fleet.js'
import { freshAddress } from './support/real.js'

// The three fleet views on the real console in front of the simulated fleet (e2e/fleet): Expiry, Backups and
// Versions read what the collector kept, on the chosen scope. Tests that change an instance put it back.
test.describe.configure({ mode: 'serial' })

// one administrator's session for the whole file, signed in by TOTP: backup codes are left to the other specs
let state
test.beforeAll(async ({ baseURL }) => {
  state = await totpState(baseURL, 'admin')
})
async function adminPage(browser) {
  const context = await browser.newContext({ storageState: state, extraHTTPHeaders: { 'X-Forwarded-For': freshAddress() } })
  return { context, page: await context.newPage() }
}

const entry = (id) => fleetData().instances.find((e) => e.id === id)
const rows = (page, name) => page.getByRole('table', { name }).locator('tbody tr')
const rowOf = (page, name, instance) => rows(page, name).filter({ has: page.getByRole('link', { name: instance, exact: true }) })

async function chooseScope(page, label) {
  await page.getByRole('button', { name: /Scope/ }).click()
  await page.locator('.scope-menu').getByRole('button', { name: new RegExp(label) }).click()
}

test('expiry lists the console key that expires in 9 days first', async ({ browser }) => {
  const { context, page } = await adminPage(browser)
  try {
    await page.goto('/expiry')
    const first = rows(page, 'What expires, soonest first').first()
    await expect(first).toBeVisible()
    const cells = first.getByRole('cell')
    await expect(cells.nth(0)).toHaveText('Console key')
    await expect(cells.nth(1)).toHaveText('Console keys')
    await expect(cells.nth(2)).toHaveText(entry('clb').name)
    // nine days at enrolment: eight full days and some hours when the test reads it
    await expect(cells.nth(3)).toHaveText(/^in [89] d$/)
    await expect(page.getByRole('heading', { level: 1, name: 'Expiry' })).toBeVisible()
    // the CA of the branch office (21 days) without a name, the staging TLS certificate (34 days)
    await expect(rowOf(page, 'What expires, soonest first', entry('branch').name).first()).toContainText('A CA expires in')
    await expect(page.getByText(/Revocation|Certificates issued/)).toHaveCount(0)
    await page.getByRole('link', { name: '30 days' }).click()
    await expect(page).toHaveURL(/horizon=30/)
    await expect(rowOf(page, 'What expires, soonest first', entry('staging').name)).toHaveCount(0)
  } finally {
    await context.close()
  }
})

test('backups show the failed and the unscheduled instances of the simulated fleet', async ({ browser, baseURL }) => {
  const session = await stateSession(baseURL, state)
  const staging = entry('staging')
  const id = fleet().ids.staging
  const { context, page } = await adminPage(browser)
  try {
    await change(staging.host, 'backup', 'unscheduled')
    await waitRound(session, id)
    await page.goto('/backups')
    const table = 'Newest archive against the objective'
    await expect(rows(page, table)).toHaveCount(12)
    await expect(rowOf(page, table, entry('cladr').name).getByRole('cell').nth(1)).toHaveText('Failed')
    await expect(rowOf(page, table, entry('cladr').name).getByRole('cell').nth(5)).toHaveText('failed')
    await expect(rowOf(page, table, staging.name).getByRole('cell').nth(1)).toHaveText('Not scheduled')
    // the unread ones are listed, never in order: unreachable, refused, too old to be read
    for (const id of ['edge', 'partner', 'legacy']) await expect(rowOf(page, table, entry(id).name).getByRole('cell').nth(1)).toHaveText('Not read')
    await expect(rowOf(page, table, entry('branch').name).getByRole('cell').nth(1)).toHaveText('Late')
    const tile = (label) => page.locator('.tile').filter({ has: page.locator('.k', { hasText: label }) })
    await expect(tile('Last run failed').locator('.v')).toHaveText('1')
    await expect(tile('Without a schedule').locator('.v')).toHaveText('1')
    await expect(tile('Not read').locator('.v')).toHaveText('4')
    await expect(page.getByRole('button', { name: /Run the scheduled backup/ })).toHaveCount(0)
  } finally {
    await change(staging.host, 'backup', 'scheduled')
    await waitRound(session, id)
    await session.api.dispose()
    await context.close()
  }
})

test('versions show the unsupported instance as too old', async ({ browser }) => {
  const { context, page } = await adminPage(browser)
  try {
    await page.goto('/versions')
    const table = 'Software by instance'
    await expect(rows(page, table)).toHaveCount(12)
    await expect(rowOf(page, table, entry('legacy').name).getByRole('cell').nth(2)).toHaveText('Too old')
    await expect(page.getByText(`Current release: ${fleetData().current_version}`)).toBeVisible()
    await expect(rowOf(page, table, entry('eu').name).getByRole('cell').nth(3)).toHaveText('RPM (EL 9)')
    await expect(rowOf(page, table, entry('prod').name).getByRole('cell').nth(4)).toHaveText('PostgreSQL 16.4')
    await expect(page.getByRole('button')).not.toContainText([/Campaign/])
  } finally {
    await context.close()
  }
})

test('scope change narrows the three views', async ({ browser }) => {
  const { context, page } = await adminPage(browser)
  const inA = fleetData().instances.filter((e) => e.labels.includes('client:a')).map((e) => e.name).sort()
  const names = (table) => rows(page, table).locator('a.nm, a.chip').allTextContents()
  try {
    // the session route serves no scope yet: the shell is given the choice its contract describes; the server
    // still filters every view by the scope parameter it receives
    await page.route('**/api/v1/auth/session', async (route) => {
      const response = await route.fetch()
      const body = await response.json()
      if (body?.data?.state === 'active') body.data.scope = { whole_fleet: true, instances: 12, labels: [{ name: 'client:a', instances: 2 }, { name: 'env:lab', instances: 2 }] }
      await route.fulfill({ response, json: body })
    })
    await page.goto('/backups')
    await expect(rows(page, 'Newest archive against the objective')).toHaveCount(12)
    const asked = page.waitForRequest((r) => r.url().includes('/api/v1/posture/backups') && new URL(r.url()).searchParams.get('scope') === 'client:a')
    await chooseScope(page, 'client:a')
    await asked
    await expect(rows(page, 'Newest archive against the objective')).toHaveCount(inA.length)
    expect((await names('Newest archive against the objective')).sort()).toEqual(inA)
    await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'Versions and drift' }).click()
    await expect(rows(page, 'Software by instance')).toHaveCount(inA.length)
    expect((await names('Software by instance')).sort()).toEqual(inA)
    await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'Expiry' }).click()
    await expect(page.getByRole('link', { name: '12 months' })).toBeVisible()
    await page.getByRole('link', { name: '12 months' }).click()
    await expect(page).toHaveURL(/horizon=365/)
    // each instance of the scope has a key and a certificate ending within a year; no other instance shows
    await expect.poll(async () => [...new Set(await names('What expires, soonest first'))].sort()).toEqual(inA)
  } finally {
    await context.close()
  }
})

test('a tile of the overview opens its view', async ({ browser }) => {
  const { context, page } = await adminPage(browser)
  try {
    await page.goto('/overview')
    await page.getByRole('link', { name: /Backups within objective/ }).click()
    await expect(page).toHaveURL(/\/backups$/)
    await expect(page.getByRole('heading', { level: 1, name: 'Backups' })).toBeVisible()
  } finally {
    await context.close()
  }
})
