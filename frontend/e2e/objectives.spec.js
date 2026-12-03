import { expect, test } from '@playwright/test'
import { fleetData, signedInContext, stateSession, totpCode, totpState } from './support/fleet.js'
import { call, freshAddress } from './support/real.js'

// Backup objectives on the real console in front of the simulated fleet: the table is put back after the change.
test.describe.configure({ mode: 'serial' })

const root = () => fleetData().instances.find((e) => e.id === 'root')
const verdictOf = (page, name) =>
  page.getByRole('table', { name: 'Newest archive against the objective' }).locator('tbody tr').filter({ has: page.getByRole('link', { name, exact: true }) }).getByRole('cell').nth(1)

test('lowering the production objective turns an instance late, with a code', async ({ browser, baseURL }) => {
  // signed in by TOTP: backup codes are left to the other specs
  const state = await totpState(baseURL, 'admin')
  const session = await stateSession(baseURL, state)
  const before = (await call(session.api, 'GET', '/objectives')).data
  const context = await browser.newContext({ storageState: state, extraHTTPHeaders: { 'X-Forwarded-For': freshAddress() } })
  const page = await context.newPage()
  try {
    // its newest archive is 20 hours old: within production's 24 hours
    await page.goto('/backups')
    await expect(verdictOf(page, root().name)).toHaveText('Within objective')

    await page.goto('/admin/objectives')
    const production = page.getByRole('spinbutton', { name: 'Newest archive no older than: env:production' })
    await expect(production).toHaveValue('24')
    await production.fill('12')
    await page.getByRole('button', { name: 'Save' }).click()
    const dialog = page.getByRole('dialog', { name: 'Backup objectives' })
    const concerned = dialog.getByRole('status')
    await expect(concerned).toContainText('Instances concerned 1')
    await expect(concerned).toContainText(root().name)
    // no code, nothing written
    expect((await call(session.api, 'GET', '/objectives')).data).toEqual(before)
    await dialog.getByLabel('Verification code').fill(await totpCode('admin'))
    await dialog.getByRole('button', { name: 'Save' }).click()
    await expect(dialog).toHaveCount(0)
    await expect(production).toHaveValue('12')

    await page.goto('/backups')
    await expect(verdictOf(page, root().name)).toHaveText('Late')
  } finally {
    const { csrf } = await call(session.api, 'PUT', '/objectives', { data: before, csrf: session.csrf, code: await totpCode('admin') })
    session.csrf = csrf
    await session.api.dispose()
    await context.close()
  }
})

test('an operator cannot open objectives', async ({ browser, baseURL }) => {
  const { context, page } = await signedInContext(browser, baseURL, 'fleet_operator')
  try {
    await page.goto('/admin/objectives')
    await expect(page.getByRole('heading', { level: 1, name: 'Page not found' })).toBeVisible()
    await expect(page.getByRole('spinbutton')).toHaveCount(0)
    // the server refuses its role as well, preview included
    const csrf = (await (await page.request.get('/api/v1/auth/session')).json()).data.csrf_token
    const headers = { 'X-CSRF-Token': csrf }
    for (const [method, path] of [['put', '/api/v1/objectives'], ['post', '/api/v1/objectives/preview']]) {
      const res = await page.request[method](path, { data: { default_hours: 1, objectives: [] }, headers })
      expect(res.status(), path).toBe(403)
      expect((await res.json()).error.code, path).toBe('forbidden')
    }
  } finally {
    await context.close()
  }
})
