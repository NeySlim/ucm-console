import { expect, test } from '@playwright/test'
import { change, fleet, fleetData, stateSession, totpState, waitRound } from './support/fleet.js'
import { call, freshAddress } from './support/real.js'

// The alerts on the real console in front of the simulated fleet (e2e/fleet), which enroll.py read four times:
// a cause seen by three polls in a row opens an alert, three polls without it close it. Sessions by TOTP.
test.describe.configure({ mode: 'serial' })

const states = {}
const stateOf = async (baseURL, role) => (states[role] ??= await totpState(baseURL, role))
async function pageOf(browser, baseURL, role) {
  const context = await browser.newContext({ storageState: await stateOf(baseURL, role), extraHTTPHeaders: { 'X-Forwarded-For': freshAddress() } })
  return { context, page: await context.newPage() }
}
async function apiOf(baseURL, role) {
  return stateSession(baseURL, await stateOf(baseURL, role))
}

const entry = (id) => fleetData().instances.find((e) => e.id === id)
const rows = (page) => page.getByRole('table', { name: 'Alerts' }).locator('tbody tr')
const rowOf = (page, id, title) => rows(page).filter({ has: page.getByRole('link', { name: entry(id).name, exact: true }) }).filter({ hasText: title })
const listed = async (session, query = '') => (await call(session.api, 'GET', `/alerts${query}`)).data.alerts
const findAlert = (alerts, id, nature) => alerts.find((a) => a.instance_id === fleet().ids[id] && a.nature === nature)

test('the simulated fleet opens its alerts after three rounds', async ({ browser, baseURL }) => {
  const session = await apiOf(baseURL, 'admin')
  const { context, page } = await pageOf(browser, baseURL, 'admin')
  try {
    const alerts = await listed(session)
    // the failed backup of the recovery site, read four times by enroll.py: an action, open since three reads
    const backup = findAlert(alerts, 'cladr', 'backup_failed')
    expect(backup).toMatchObject({ dimension: 'backup', severity: 'action' })
    expect(['open', 'acknowledged']).toContain(backup.state)
    // Client A's changed certificate suspends it: its link alert opens at the first read, the others at the third
    expect(findAlert(alerts, 'cla', 'link_tls_mismatch')).toMatchObject({ dimension: 'link', severity: 'action', concordant_reads: 1 })
    for (const a of alerts.filter((x) => x.nature !== 'link_tls_mismatch')) expect(a.concordant_reads, `${a.name} ${a.nature}`).toBeGreaterThanOrEqual(3)
    // nothing else than the codes and instants of B9 and the console's own names
    expect(Object.keys(backup).sort()).toEqual(['acknowledged_at', 'acknowledged_by', 'acknowledged_by_name', 'closed_at', 'concordant_reads', 'dimension', 'id', 'instance_id', 'name', 'nature', 'opened_at', 'severity', 'severity_changed_at', 'state'])
    await page.goto('/alerts')
    await expect(page.getByRole('heading', { level: 1, name: 'Alerts' })).toBeVisible()
    await expect(rows(page)).toHaveCount(alerts.length)
    const row = rowOf(page, 'cladr', 'The last scheduled backup failed')
    await expect(row).toHaveCount(1)
    await expect(row.getByRole('img', { name: 'Action required' })).toBeVisible()
    await expect(page.getByText('An alert carries the instance, the state and the time.', { exact: false })).toBeVisible()
  } finally {
    await session.api.dispose()
    await context.close()
  }
})

test('an unreachable instance has its alert open', async ({ browser, baseURL }) => {
  const session = await apiOf(baseURL, 'admin')
  const { context, page } = await pageOf(browser, baseURL, 'admin')
  try {
    // enroll.py polls Edge until `down` has been read three times: the alert is open before any test runs
    expect(findAlert(await listed(session), 'edge', 'down')).toMatchObject({ dimension: 'availability', severity: 'action', state: 'open' })
    await page.goto('/alerts')
    const row = rowOf(page, 'edge', /Unreachable/)
    await expect(row).toHaveCount(1)
    await expect(row.getByRole('img', { name: 'Action required' })).toBeVisible()
    await expect(row.locator('[data-state]')).toHaveText('Open')
  } finally {
    await session.api.dispose()
    await context.close()
  }
})

test('acknowledging writes the operator name and an audit entry', async ({ browser, baseURL }) => {
  const admin = await apiOf(baseURL, 'admin')
  const { context, page } = await pageOf(browser, baseURL, 'fleet_operator')
  try {
    await page.goto('/alerts')
    // the operator of client:a lists the alerts of its two instances only
    await expect(rows(page).first()).toBeVisible()
    const names = await rows(page).locator('a.chip').allTextContents()
    expect(names.every((n) => [entry('cla').name, entry('cladr').name].includes(n))).toBe(true)
    const row = rowOf(page, 'cladr', 'The last scheduled backup failed')
    await expect(row).toHaveCount(1)
    await row.getByRole('button', { name: 'Acknowledge' }).click()
    await expect(row.locator('[data-state]')).toHaveText('Acknowledged')
    await expect(row.getByRole('cell').nth(4)).toHaveText('Fleet Operator')
    await expect(row.getByRole('button')).toHaveCount(0)
    // still in the open list once read again, until the cause goes
    await page.reload()
    await expect(page.getByRole('link', { name: /^Open · \d+$/ })).toHaveAttribute('aria-current', 'true')
    await expect(rowOf(page, 'cladr', 'The last scheduled backup failed').locator('[data-state]')).toHaveText('Acknowledged')
    const [written] = (await call(admin.api, 'GET', `/audit?action=alert_acknowledged&instance=${fleet().ids.cladr}`)).data.entries
    expect(written).toMatchObject({ action: 'alert_acknowledged', result: 'ok', instance_name: entry('cladr').name })
    expect(written.details).toMatchObject({ dimension: 'backup', nature: 'backup_failed' })
  } finally {
    await admin.api.dispose()
    await context.close()
  }
})

test('an alert closes by itself when the simulated instance recovers', async ({ browser, baseURL }) => {
  test.setTimeout(420000)
  const session = await apiOf(baseURL, 'admin')
  const eu = entry('eu')
  const id = fleet().ids.eu
  const maintenance = async () => findAlert(await listed(session, '?state=all&days=1'), 'eu', 'maintenance')
  const { context, page } = await pageOf(browser, baseURL, 'admin')
  try {
    expect(await maintenance()).toBeUndefined()
    await change(eu.host, 'mode', 'maintenance')
    // three polls that see the cause open it: the collector's own rounds may come in between
    for (let round = 0; round < 8 && !(await maintenance()); round += 1) await waitRound(session, id)
    const opened = await maintenance()
    expect(opened).toMatchObject({ state: 'open', severity: 'watch' })
    await page.goto('/alerts')
    await expect(rowOf(page, 'eu', 'Maintenance in progress').locator('[data-state]')).toHaveText('Open')
    await change(eu.host, 'mode', 'up')
    for (let round = 0; round < 8 && (await maintenance()).state !== 'closed'; round += 1) await waitRound(session, id)
    expect(await maintenance()).toMatchObject({ id: opened.id, state: 'closed', acknowledged_by: null })
    await page.reload()
    await expect(rowOf(page, 'eu', 'Maintenance in progress')).toHaveCount(0)
    await page.getByRole('link', { name: 'All, 30 days' }).click()
    await expect(rowOf(page, 'eu', 'Maintenance in progress').locator('[data-state]')).toHaveText('Closed by itself')
  } finally {
    await change(eu.host, 'mode', 'up')
    await session.api.dispose()
    await context.close()
  }
})

test('a viewer sees no acknowledge button', async ({ browser, baseURL }) => {
  const { context, page } = await pageOf(browser, baseURL, 'fleet_viewer')
  try {
    await page.goto('/alerts')
    await expect(rowOf(page, 'clb', 'Console key expires')).toHaveCount(1)
    await expect(page.locator('[data-state="open"]').first()).toBeVisible()
    await expect(page.getByRole('button', { name: 'Acknowledge' })).toHaveCount(0)
  } finally {
    await context.close()
  }
})

test('the rail count matches the open list', async ({ browser, baseURL }) => {
  const session = await apiOf(baseURL, 'admin')
  const { context, page } = await pageOf(browser, baseURL, 'admin')
  const badge = page.getByRole('navigation', { name: 'Main navigation' }).locator('a[href="/alerts"] .cnt')
  try {
    await page.goto('/alerts')
    // the badge counts the alerts still open, not yet acknowledged, as the server counts them; the collector
    // keeps polling, so the three are read again until they agree
    await expect
      .poll(async () => {
        await page.reload()
        await expect(rows(page).first()).toBeVisible()
        const shown = (await badge.count()) ? Number(await badge.textContent()) : 0
        const open = await page.locator('tbody [data-state="open"]').count()
        const { total } = (await call(session.api, 'GET', '/alerts/count')).data
        return [shown, open, total].join(' ')
      }, { timeout: 60000 })
      .toMatch(/^(\d+) \1 \1$/)
    // the alert acknowledged above stays in the filter "Open · N" (every live alert), never in the badge; the badge,
    // its label, the rows and the filter are read in one pass, as the badge refreshes on its own
    await expect.poll(async () => {
      const shown = (await badge.count()) ? Number(await badge.textContent()) : 0
      const label = (await badge.count()) ? await badge.getAttribute('aria-label') : null
      const acknowledged = await page.locator('tbody [data-state="acknowledged"]').count()
      const filter = await page.getByRole('link', { name: `Open · ${shown + acknowledged}`, exact: true }).count()
      return [shown > 0, label === `${shown} alert${shown === 1 ? '' : 's'} not acknowledged`, acknowledged > 0, filter === 1].join(' ')
    }, { timeout: 30000 }).toBe('true true true true')
    // the operator of client:a: its own scope's count
    const operator = await pageOf(browser, baseURL, 'fleet_operator')
    try {
      await operator.page.goto('/alerts')
      await expect(rows(operator.page).first()).toBeVisible()
      const open = await operator.page.locator('tbody [data-state="open"]').count()
      const own = operator.page.getByRole('navigation', { name: 'Main navigation' }).locator('a[href="/alerts"] .cnt')
      if (open) await expect(own).toHaveText(String(open))
      else await expect(own).toHaveCount(0)
    } finally {
      await operator.context.close()
    }
  } finally {
    await session.api.dispose()
    await context.close()
  }
})

test('the console key at nine days opens a needs-attention alert', async ({ browser, baseURL }) => {
  const session = await apiOf(baseURL, 'admin')
  const { context, page } = await pageOf(browser, baseURL, 'admin')
  try {
    expect(findAlert(await listed(session), 'clb', 'key_expires_soon')).toMatchObject({ dimension: 'link', severity: 'watch', state: 'open' })
    await page.goto('/alerts')
    // nine days at enrolment: eight full days and some hours when the test reads it
    const row = rowOf(page, 'clb', /Console key expires in [89] days/)
    await expect(row).toHaveCount(1)
    await expect(row.getByRole('img', { name: 'Needs attention' })).toBeVisible()
    await expect(row.locator('[data-state]')).toHaveText('Open')
    await expect(row.getByRole('button', { name: 'Acknowledge' })).toBeVisible()
  } finally {
    await session.api.dispose()
    await context.close()
  }
})
