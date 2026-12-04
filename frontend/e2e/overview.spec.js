import { expect, test } from '@playwright/test'
import { fleet, fleetData, signedInContext } from './support/fleet.js'

// The overview of the real console in front of the simulated fleet (mode `fleet` of scripts/ci/e2e.sh). Other
// fleet specs may stop an instance for a while: figures are compared with the server's answer of the moment.

const NAMES = () => fleetData().instances.map((e) => e.name)

async function api(page, path) {
  const res = await page.request.get(`/api/v1${path}`)
  expect(res.ok(), `${path}: ${res.status()}`).toBeTruthy()
  return (await res.json()).data
}

const tile = (page, name) => page.locator('.tile', { has: page.locator('.k', { hasText: name }) }).locator('.v')
const matrixNames = (page) => page.locator('.matrix a.nm').allTextContents()
const causes = (page) => page.locator('.queue li[data-cause]')
// a line's `data-cause` is `<ids>:<dimension>:<nature>`: the server's lines it holds, one per instance
const heldBy = (keys) => keys.flatMap((k) => { const [ids, dim, nature] = k.split(':'); return ids.split(',').map((id) => `${id}:${dim}:${nature}`) })

async function opened(page) {
  await page.goto('/overview')
  await expect(page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  await expect(page.locator('.matrix a.nm').first()).toBeVisible()
}

test('tiles, queue and matrix match the simulated fleet', async ({ browser, baseURL }) => {
  test.setTimeout(300000)
  const { context, page } = await signedInContext(browser, baseURL, 'fleet_viewer')
  try {
    await expect(async () => {
      await opened(page)
      const [overview, collector] = await Promise.all([api(page, '/posture/overview'), api(page, '/collector')])
      const { by_dimension: dims, instances } = overview.tiles
      expect(instances).toBe(12)
      await expect(tile(page, 'Instances answering')).toHaveText(`${collector.instances.answering} / ${collector.instances.total}`, { timeout: 2000 })
      // the active CAs of the fresh answers, not the instances in order
      const cas = overview.tiles.authorities
      await expect(tile(page, 'Authorities')).toHaveText(cas.read ? String(cas.active) : '–', { timeout: 2000 })
      const backupsRead = dims.backup.ok + dims.backup.watch + dims.backup.action
      await expect(tile(page, 'Backups within objective')).toHaveText(`${dims.backup.ok} / ${backupsRead}`, { timeout: 2000 })
      // one figure over the versions read at the last poll, served for the tile and the Versions card alike
      await expect(tile(page, 'On the current release')).toHaveText(`${overview.versions.on_current} / ${overview.versions.read}`, { timeout: 2000 })
      expect((await matrixNames(page)).sort()).toEqual(overview.matrix.map((r) => r.name).sort())
      // one line per cause: every line of the server is held by one, under its instance
      const keys = await causes(page).evaluateAll((items) => items.map((i) => i.dataset.cause))
      expect(heldBy(keys).sort()).toEqual(overview.queue.map((l) => `${l.instance_id}:${l.dimension}:${l.nature}`).sort())
      expect(keys.length).toBeLessThan(overview.queue.length)
    }).toPass({ timeout: 60000 })
    // what the mockup's fleet shows, read through the real collector
    expect((await matrixNames(page)).sort()).toEqual(NAMES().sort())
    const clientA = page.locator('tr', { has: page.getByRole('link', { name: 'Client A', exact: true }) })
    await expect(clientA.getByRole('img', { name: 'Console link: TLS certificate to confirm' })).toHaveAttribute('data-verdict', 'bad')
    await expect(clientA.getByRole('img', { name: 'Backup: Not read' })).toHaveAttribute('data-verdict', 'na')
    const cla = causes(page).filter({ hasText: 'TLS certificate changed' })
    await expect(cla.getByRole('link', { name: 'Client A', exact: true })).toBeVisible()
    await expect(causes(page).filter({ hasText: 'The last scheduled backup failed' })).toContainText('Client A, recovery site')
    await expect(causes(page).filter({ hasText: 'Console key expires in' })).toContainText('Client B')
    await expect(page.getByRole('columnheader', { name: 'Revocation' })).toHaveCount(0)
    await expect(page.locator('.hz-dot[href]').first()).toBeVisible()
    // the CAs within 90 days (Branch office 21 d, Production PKI 75 d): queue, tile, matrix and horizon agree;
    // fleet.spec.js stops Branch office for a few rounds, so the page is read again until it answers
    await expect(async () => {
      await opened(page)
      for (const id of ['branch', 'prod']) {
        const name = fleetData().instances.find((e) => e.id === id).name
        await expect(causes(page).filter({ hasText: 'A CA expires in' }).filter({ has: page.getByRole('link', { name, exact: true }) })).toHaveCount(1, { timeout: 2000 })
        const row = page.locator('tr', { has: page.getByRole('link', { name, exact: true }) })
        await expect(row.getByRole('img', { name: /^Expiry: A CA expires in \d+ days$/ })).toHaveAttribute('data-verdict', 'bad', { timeout: 2000 })
        await expect(page.locator(`.hz-dot[href$="/instances/${fleet().ids[id]}"]`).first()).toBeAttached({ timeout: 2000 })
      }
      await expect(page.locator('.tile', { hasText: 'Authorities' })).toContainText('2 instances with a CA expiring within 90 days', { timeout: 2000 })
    }).toPass({ timeout: 150000 })
    await page.goto('/expiry')
    for (const id of ['branch', 'prod']) {
      const name = fleetData().instances.find((e) => e.id === id).name
      const row = page.getByRole('table', { name: 'What expires, soonest first' }).locator('tbody tr').filter({ has: page.getByRole('link', { name, exact: true }) })
      await expect(row.filter({ hasText: 'Nearest authority expiry' })).toHaveCount(1)
    }
  } finally {
    await context.close()
  }
})

test('changing the scope changes every figure', async ({ browser, baseURL }) => {
  const { context, page } = await signedInContext(browser, baseURL, 'admin')
  try {
    // the scope choices come from the session route as the console serves them
    await opened(page)
    await expect(page.locator('.matrix a.nm')).toHaveCount(12)
    const whole = await api(page, '/posture/overview')
    await expect(tile(page, 'On the current release')).toContainText(`/ ${whole.versions.read}`)
    const before = await page.locator('.tiles .v').allTextContents()

    const asked = page.waitForRequest((r) => r.url().includes('/api/v1/posture/overview') && new URL(r.url()).searchParams.get('scope') === 'client:a')
    await page.getByRole('button', { name: /Scope/ }).click()
    await page.getByRole('button', { name: /client:a/ }).click()
    await asked
    const scoped = await api(page, '/posture/overview?scope=client:a')
    await expect(page.locator('.matrix a.nm')).toHaveCount(2)
    expect((await matrixNames(page)).sort()).toEqual(['Client A', 'Client A, recovery site'])
    await expect(tile(page, 'On the current release')).toContainText(`/ ${scoped.versions.read}`)
    const read = scoped.tiles.by_dimension.backup
    await expect(tile(page, 'Backups within objective')).toHaveText(`${read.ok} / ${read.ok + read.watch + read.action}`)
    await expect(tile(page, 'Instances answering')).toContainText('/ 2')
    const after = await page.locator('.tiles .v').allTextContents()
    after.forEach((value, i) => expect(value, `tile ${i}`).not.toBe(before[i]))
    let shown = []
    await expect(async () => {
      shown = await causes(page).evaluateAll((items) => items.map((i) => i.dataset.cause))
      expect(heldBy(shown).sort()).toEqual(scoped.queue.map((l) => `${l.instance_id}:${l.dimension}:${l.nature}`).sort())
    }).toPass({ timeout: 20000 })
    const ids = new Set(Object.entries(fleet().ids).filter(([key]) => ['cla', 'cladr'].includes(key)).map(([, id]) => String(id)))
    const owners = heldBy(shown).map((k) => k.split(':')[0])
    expect(owners.every((id) => ids.has(id))).toBe(true)
    const marks = await page.locator('.hz-dot[href]').evaluateAll((items) => items.map((i) => i.getAttribute('href').split('/').pop()))
    expect(marks.length).toBeGreaterThan(0)
    expect(marks.every((id) => ids.has(id))).toBe(true)
  } finally {
    await context.close()
  }
})

test('an operator scoped to a label sees no other instance name', async ({ browser, baseURL }) => {
  const { context, page } = await signedInContext(browser, baseURL, 'fleet_operator')
  try {
    await opened(page)
    await expect(page.locator('.matrix a.nm')).toHaveCount(2)
    const mine = await api(page, '/posture/overview')
    await expect(tile(page, 'On the current release')).toContainText(`/ ${mine.versions.read}`)
    await expect(page.locator('.hz-dot[href]').first()).toBeAttached()
    // nowhere on the page: text, titles and accessible names included
    const html = await page.content()
    for (const name of NAMES().filter((n) => !['Client A', 'Client A, recovery site'].includes(n))) {
      expect(html, name).not.toContain(name)
    }
  } finally {
    await context.close()
  }
})

test('a cause leads to its view', async ({ browser, baseURL }) => {
  const { context, page } = await signedInContext(browser, baseURL, 'fleet_viewer')
  try {
    await opened(page)
    const backup = causes(page).filter({ hasText: 'The last scheduled backup failed' })
    await backup.getByRole('link', { name: 'Backups' }).click()
    await expect(page).toHaveURL(/\/backups$/)
    await opened(page)
    const edge = causes(page).filter({ hasText: /^Unreachable for/ }).filter({ hasText: 'Edge container' })
    await edge.getByRole('link', { name: 'Diagnose' }).click()
    await expect(page).toHaveURL(new RegExp(`/instances/${fleet().ids.edge}$`))
    await opened(page)
    await page.locator('tr', { has: page.getByRole('link', { name: 'Production PKI' }) }).locator('[data-dimension="version"]').click()
    await expect(page).toHaveURL(/\/versions$/)
  } finally {
    await context.close()
  }
})
