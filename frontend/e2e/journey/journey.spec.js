import { expect, test } from '@playwright/test'
import { POLL_NOW_EVERY, backupRun, channel, fingerprintOf, firstAccess, keyOf, keyOpens, unexpected, urlOf, watchRefusals } from './support.js'

// An administrator's journey, from the first start to the removal of an instance, in one browser context, against
// the console in its image and real UCM instances (scripts/ci/bench.sh). Everything goes through the interface;
// UCM's own API only makes what the instances would do alone (a backup) and reads what the console cannot show
// (a key refused after its removal). A fresh code is one of the administrator's backup codes.
test.describe.configure({ mode: 'serial' })

const CONFIRM = 'I compared the fingerprint with the instance’s and they match'
const errors = []
const ids = {}
const lastAsked = {}
const codes = []
let context
let page
let watched = []

const fresh = () => {
  const code = codes.shift()
  expect(code, 'a backup code is left').toBeTruthy()
  return code
}

test.beforeAll(async ({ browser }) => {
  context = await browser.newContext({ baseURL: process.env.JOURNEY_CONSOLE_URL, ignoreHTTPSErrors: true, viewport: { width: 1440, height: 900 } })
  page = await context.newPage()
  watched = watchRefusals(page)
})

test.afterAll(async () => {
  await context?.close()
})

const logged = () => [...watched, ...errors]

/** The wizard on `name`, up to its third step with the fingerprint compared; returns the dialog. */
async function toKey(name, { address = name, labels = '' } = {}) {
  await page.goto('/instances')
  await page.locator('[data-add]').first().click()
  const dialog = page.getByRole('dialog', { name: 'Add an instance' })
  await dialog.getByLabel('Name').fill(name)
  await dialog.getByLabel('Address').fill(urlOf(address))
  if (labels) await dialog.getByLabel('Labels').fill(labels)
  await dialog.getByRole('button', { name: 'Connect' }).click()
  await expect(dialog.getByText('Step 2 of 3')).toBeVisible()
  // out of band: the fingerprint the seed read on the instance is the one the wizard shows, in full
  await expect(dialog.locator('[data-fingerprint]')).toHaveText(fingerprintOf(address))
  await expect(dialog.getByRole('button', { name: 'Next' })).toBeDisabled()
  await dialog.getByLabel(CONFIRM).check()
  await dialog.getByRole('button', { name: 'Next' }).click()
  await expect(dialog.getByText('Step 3 of 3')).toBeVisible()
  return dialog
}

async function submitKey(dialog, key) {
  await dialog.getByLabel('API key').fill(key)
  await dialog.getByLabel('Verification code').fill(fresh())
  const added = page.waitForResponse((r) => r.request().method() === 'POST' && new URL(r.url()).pathname === '/api/v1/instances')
  await dialog.getByRole('button', { name: 'Add the instance' }).click()
  await added
}

/** Adds the bench instance `name` with the journey's key; `found` is the sentence the checks give about it. */
async function addInstance(name, { labels, found }) {
  const dialog = await toKey(name, { labels })
  await submitKey(dialog, keyOf(name, 'journey'))
  // adding an instance asks for its first read: the next ask waits its turn too
  lastAsked[name] = Date.now()
  await expect(page.getByText(`${name} was added. Its first poll is under way.`)).toBeVisible()
  await expect(dialog.getByText('The console read the state and the key of the instance.')).toBeVisible()
  await expect(dialog.getByText(found)).toBeVisible()
  await expect(dialog.getByText('Scopes: read:instance')).toBeVisible()
  return dialog
}

async function closeWizard(dialog) {
  await dialog.getByRole('button', { name: 'Close the window' }).click()
  await expect(page).toHaveURL(/\/instances$/)
}

/** The page of the instance `name`, opened from the list as an operator would. */
async function openInstance(name) {
  await page.goto('/instances')
  await page.locator(`[data-instance="${name}"]`).click()
  await expect(page.getByRole('heading', { level: 1, name: new RegExp(`^${name}`) })).toBeVisible()
  ids[name] = page.url().match(/\/instances\/(\d+)/)[1]
}

/**
 * Asks the collector for a read of `name` (the button of its page) and checks, again until it holds, what the
 * reads change: the page is read again after each poll, nothing waits for a fixed time. Two asks of one instance
 * are at least POLL_NOW_EVERY apart, so the console never refuses one.
 */
async function pollUntil(name, check, timeout = 300000) {
  await expect(async () => {
    await page.goto(`/instances/${ids[name]}`)
    const poll = page.locator('[data-poll]')
    await expect(poll).toBeEnabled()
    const wait = (POLL_NOW_EVERY + 1) * 1000 - (Date.now() - (lastAsked[name] ?? 0))
    if (wait > 0) await page.waitForTimeout(wait)
    const sent = page.waitForResponse((r) => r.request().method() === 'POST' && r.url().endsWith(`/instances/${ids[name]}/poll`))
    await poll.click()
    await sent
    lastAsked[name] = Date.now()
    await expect(poll).toBeEnabled()
    await check()
  }).toPass({ timeout, intervals: [1000, 3000, 5000] })
}

/** Reads the page again until `check` holds, never asking for a read: only the collector's own period brings the change (a stopped instance is read after 2, 4, 8, 16 times that period). */
const reloadUntil = (check, timeout = 480000) => expect(check).toPass({ timeout, intervals: [2000] })

const alertRow = (title) => page.getByRole('table', { name: 'Alerts' }).locator('tbody tr').filter({ has: page.getByRole('link', { name: 'stable', exact: true }) }).filter({ hasText: title })

test('first admin signs in and enrols a second factor', async () => {
  await page.goto('/overview')
  await expect(page).toHaveURL(/\/sign-in\?next=/)
  const access = await firstAccess(page, process.env.JOURNEY_ADMIN_USERNAME, process.env.JOURNEY_ADMIN_PASSWORD)
  codes.push(...access.codes)
  // nothing yet to watch
  await expect(page.getByText('No instance yet')).toBeVisible()
})

test('adds the SQLite instance with a pinned key', async () => {
  const dialog = await addInstance('stable', { labels: 'env:production, site:lyon', found: /^UCM 3\.4\S*, Single node, instance ID \S+$/ })
  await closeWizard(dialog)
  await expect(page.locator('[data-instance="stable"]')).toBeVisible()
  await openInstance('stable')
  // the pin the console holds is the key the instance presents
  await expect(page.locator('[data-card="link"] [data-pin]')).toBeVisible()
  await expect(page.locator('[data-card="link"]')).toContainText('Pinned key (SHA-256)')
  await pollUntil('stable', () => expect(page.locator('h1 [data-state]')).toHaveAttribute('data-state', 'up', { timeout: 3000 }))
})

test('adds the PostgreSQL instance and the cluster', async () => {
  const pg = await addInstance('pg', { labels: 'env:production', found: /^UCM 3\.4\S*, Single node, instance ID \S+$/ })
  await closeWizard(pg)
  const ha = await addInstance('ha', { labels: 'env:production', found: /^UCM 3\.4\S*, Cluster, instance ID \S+$/ })
  await expect(ha.getByText(/^This instance runs as a cluster:/)).toBeVisible()
  await closeWizard(ha)
  await expect(page.locator('[data-instance]')).toHaveCount(3)
})

test('the cluster shows two nodes', async () => {
  await openInstance('ha')
  await pollUntil('ha', () => expect(page.locator('[data-card="nodes"] tbody tr')).toHaveCount(2, { timeout: 3000 }))
  const nodes = await page.locator('[data-card="nodes"] tbody tr .nm').allTextContents()
  expect(nodes.sort()).toEqual(['ha-1', 'ha-2'])
  await expect(page.locator('[data-card="nodes"] [data-node-state="current"]')).toHaveCount(2)
})

test('a too-wide key is refused in the assistant', async () => {
  // `next` is not in the console: the key reaches more than the console needs, the assistant says which scope
  const dialog = await toKey('wide-key-check', { address: 'next' })
  await submitKey(dialog, keyOf('next', 'wide'))
  await expect(dialog.getByRole('alert')).toContainText('This key carries more than the console needs (write:certificates).')
  await expect(dialog.getByRole('button', { name: 'Add the instance' })).toBeDisabled()
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await page.goto('/instances')
  await expect(page.locator('[data-instance="wide-key-check"]')).toHaveCount(0)
  await expect(page.locator('[data-instance]')).toHaveCount(3)
})

const tile = (name) => page.locator('.tile', { has: page.locator('.k', { hasText: name }) }).locator('.v')

test('overview shows three instances answering and their posture', async () => {
  await expect(async () => {
    await page.goto('/overview')
    await expect(page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
    await expect(page.locator('.matrix a.nm')).toHaveCount(3)
    await expect(tile('Instances answering')).toHaveText('3 / 3', { timeout: 5000 })
  }).toPass({ timeout: 180000 })
  expect((await page.locator('.matrix a.nm').allTextContents()).sort()).toEqual(['ha', 'pg', 'stable'])
  for (const name of ['stable', 'pg', 'ha']) {
    const row = page.locator('tr', { has: page.getByRole('link', { name, exact: true }) })
    await expect(row.locator('a[data-dimension]')).toHaveCount(6)
    await expect(row.locator('a[data-dimension="availability"] [data-verdict]')).toHaveAttribute('data-verdict', 'ok')
  }
  await expect(page.locator('.tiles .tile')).toHaveCount(4)
})

test('french interface on the overview', async () => {
  await page.evaluate(() => localStorage.setItem('ucm-console-language', 'fr'))
  await page.reload()
  await expect(page.getByRole('heading', { level: 1, name: 'Posture du parc' })).toBeVisible()
  await expect(tile('Instances qui répondent')).toBeVisible()
  await expect(tile('Sauvegardes dans l’objectif')).toBeVisible()
  await page.evaluate(() => localStorage.setItem('ucm-console-language', 'en'))
  await page.reload()
  await expect(page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
})

test('stopping an instance opens an alert after three rounds and the overview queue lists it', async () => {
  // the collector reads every 10 s instead of every minute: the setting is the administrator's, changed in the console
  await page.goto('/admin/settings')
  await page.getByLabel('Poll every').fill('10')
  await page.getByRole('button', { name: 'Save' }).click()
  const step = page.getByRole('dialog')
  await step.getByLabel('Verification code').fill(fresh())
  await step.getByRole('button', { name: 'Confirm' }).click()
  await expect(page.getByText('Settings saved.')).toBeVisible()

  await openInstance('stable')
  await channel('stop', 'stable')
  await reloadUntil(async () => {
    await page.goto('/alerts')
    await expect(alertRow(/Unreachable/).locator('[data-state]')).toHaveText('Open', { timeout: 3000 })
  })
  await page.goto('/overview')
  await expect(page.locator(`.queue li[data-cause="${ids.stable}:availability:down"]`)).toBeVisible()
  await expect(page.locator(`.queue li[data-cause="${ids.stable}:availability:down"]`)).toContainText('stable')
})

test('acknowledge', async () => {
  await page.goto('/alerts')
  const row = alertRow(/Unreachable/)
  await row.getByRole('button', { name: 'Acknowledge' }).click()
  await expect(row.locator('[data-state]')).toHaveText('Acknowledged')
  await expect(row.getByRole('button')).toHaveCount(0)
})

test('restart closes it by itself', async () => {
  await channel('start', 'stable')
  await pollUntil('stable', async () => {
    await page.goto('/alerts')
    await page.getByRole('link', { name: 'All, 30 days' }).click()
    await expect(alertRow(/Cause gone: /).locator('[data-state]')).toHaveText('Closed by itself', { timeout: 3000 })
  })
  await page.goto('/alerts')
  await expect(alertRow(/Unreachable/)).toHaveCount(0)
})

test('a backup run on the instance moves it within objective', async () => {
  const row = () => page.getByRole('table', { name: 'Newest archive against the objective' }).locator('tbody tr').filter({ has: page.getByRole('link', { name: 'stable', exact: true }) })
  const newest = async () => {
    const at = await row().locator('time[datetime]').first().getAttribute('datetime', { timeout: 3000 }).catch(() => null)
    return at ? Date.parse(at) : 0
  }
  // a fresh read first: the instance's own schedule may have run since the console last read it
  await pollUntil('stable', async () => {
    await page.goto('/backups')
    await expect(row()).toBeVisible({ timeout: 3000 })
  })
  const before = await newest()
  expect(before, 'the newest archive is read before the run').toBeGreaterThan(0)
  test.info().annotations.push({ type: 'newest archive before the run', description: String(before) })
  const ran = Date.now()
  await backupRun('stable')
  // only an archive written by this run counts: newer than the one read before, and not older than the call
  await pollUntil('stable', async () => {
    await page.goto('/backups')
    await expect(row().getByRole('cell').nth(1)).toHaveText('Within objective', { timeout: 3000 })
    const at = await newest()
    expect(at, 'the newest archive is newer than before the run').toBeGreaterThan(before)
    expect(at, 'the newest archive was written after the run began').toBeGreaterThanOrEqual(ran - 2000)
  })
})

test('creates an operator scoped to one label, who sees one instance only', async ({ browser }) => {
  await page.goto('/admin/operators')
  await expect(page.getByRole('heading', { level: 2, name: 'Operators' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an operator' }).click()
  const dialog = page.getByRole('dialog', { name: 'Create an operator' })
  await dialog.getByLabel(/^Username/).fill('lyon-viewer')
  await dialog.getByRole('radio', { name: 'Instances with these labels' }).check()
  await dialog.getByLabel('site:lyon', { exact: true }).check()
  await dialog.getByLabel('Verification code').fill(fresh())
  await dialog.getByRole('button', { name: /^(Confirm|Create the operator)$/ }).click()
  const shown = page.getByRole('dialog', { name: 'Temporary password' })
  const temporary = (await shown.getByTestId('temporary-password').textContent()).trim()
  await shown.getByRole('button', { name: 'Close' }).last().click()
  await expect(page.getByRole('row').filter({ hasText: 'lyon-viewer' })).toContainText('site:lyon')

  // the second session: its own browser context, its first access through the interface
  const other = await browser.newContext({ baseURL: process.env.JOURNEY_CONSOLE_URL, ignoreHTTPSErrors: true, viewport: { width: 1440, height: 900 } })
  const theirs = await other.newPage()
  const seen = watchRefusals(theirs)
  try {
    await firstAccess(theirs, 'lyon-viewer', temporary)
    await expect(theirs.locator('.matrix a.nm')).toHaveCount(1)
    await expect(theirs.locator('.matrix a.nm')).toHaveText('stable')
    await expect(theirs.locator('a[href="/admin"], a[href="/audit"]')).toHaveCount(0)
    await theirs.goto('/instances')
    await expect(theirs.locator('[data-instance]')).toHaveCount(1)
    await expect(theirs.locator('[data-instance="stable"]')).toBeVisible()
    await theirs.goto('/admin/operators')
    await expect(theirs.getByRole('heading', { level: 1, name: 'Page not found' })).toBeVisible()
  } finally {
    errors.push(...seen)
    await other.close()
  }
})

test('the legacy generation instance carries its console link sentence', async () => {
  const dialog = await addInstance('old', { labels: 'env:legacy', found: /^UCM 3\.1\S*, Single node, instance ID \S+$/ })
  await expect(dialog.getByText('UCM older than 3.5: this key reaches more than its scopes. Update the instance.')).toBeVisible()
  await closeWizard(dialog)
  await openInstance('old')
  await expect(page.locator('[data-card="link"]')).toContainText('This key only, encrypted. No CA key, no archive, no password.')
})

test('removes an instance: name, code, key revoked on the instance', async () => {
  const key = keyOf('old', 'journey')
  expect(await keyOpens('old', key)).toBe(true)
  await openInstance('old')
  await page.getByRole('button', { name: 'More actions for old' }).click()
  await page.getByRole('menuitem', { name: 'Remove from the console' }).click()
  const box = page.getByRole('dialog', { name: 'Remove old?' })
  const remove = box.getByRole('button', { name: 'Remove', exact: true })
  await expect(remove).toBeDisabled()
  await box.getByLabel('Type the name of the instance to confirm').fill('old')
  await box.getByLabel('Verification code').fill(fresh())
  await remove.click()
  await expect(page.getByText('old was removed and its key revoked.')).toBeVisible()
  await expect(page).toHaveURL(/\/instances$/)
  await expect(page.locator('[data-instance="old"]')).toHaveCount(0)
  // on the instance itself, the key no longer opens anything
  await expect.poll(() => keyOpens('old', key), { timeout: 30000 }).toBe(false)
})

test('audit log lists the steps above and the chain verifies', async () => {
  await page.goto('/audit')
  await expect(page.getByRole('heading', { level: 1, name: 'Audit log' })).toBeVisible()
  const steps = [
    ['second_factor_enrolled', 'Second factor set up', 2],
    ['settings_changed', 'Changed a console setting', 1],
    ['instance_added', 'Instance added', 4],
    ['alert_acknowledged', 'Acknowledged an alert', 1],
    ['operator_created', 'Operator created', 1],
    ['instance_removed', 'Instance removed', 1],
  ]
  const search = page.getByRole('searchbox', { name: 'Operator, action, instance…' })
  for (const [code, label, count] of steps) {
    await search.fill(code)
    const rows = page.getByRole('row').filter({ hasText: label })
    await expect(rows.first()).toBeVisible()
    await expect(async () => expect(await rows.count(), label).toBeGreaterThanOrEqual(count)).toPass({ timeout: 10000 })
  }
  await search.fill('')
  await page.getByRole('button', { name: 'Verify the chain' }).click()
  await expect(page.getByRole('status').filter({ hasText: /^Chain intact: \d+ entries verified\.$/ })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('no error in the browser console on the whole journey', async () => {
  expect(unexpected(logged())).toEqual([])
})
