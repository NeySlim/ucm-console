import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import { fleet, fleetData, totpState } from './support/fleet.js'
import { freshAddress } from './support/real.js'

// The Instances zone on the real console in front of the simulated fleet: the list of the twelve instances, its
// groupings and export, one instance page, in English. Elements are found by their data attributes.
// Another spec stops one instance for a while: what it may change is awaited, never assumed.

const sessions = {}
async function pageAs(browser, baseURL, role) {
  sessions[role] ??= await totpState(baseURL, role)
  const context = await browser.newContext({ storageState: sessions[role], extraHTTPHeaders: { 'X-Forwarded-For': freshAddress() }, acceptDownloads: true })
  return { context, page: await context.newPage() }
}

const byId = () => Object.fromEntries(fleetData().instances.map((e) => [e.id, e]))
const row = (page, name) => page.locator('tbody tr', { has: page.locator(`[data-instance="${name}"]`) })
const groupLines = (page) => page.locator('tbody tr.grp').allTextContents()

test('list shows the twelve simulated instances with their states', async ({ browser, baseURL }) => {
  const { context, page } = await pageAs(browser, baseURL, 'fleet_viewer')
  try {
    await page.goto('/instances')
    await expect(page.locator('[data-instance]')).toHaveCount(12)
    await expect(async () => {
      await page.reload()
      await expect(page.locator('[data-instance]')).toHaveCount(12)
      for (const entry of Object.values(byId())) {
        await expect(row(page, entry.name).locator('[data-state]'), entry.name).toHaveAttribute('data-state', entry.expected_state, { timeout: 1000 })
      }
    }).toPass({ timeout: 150000 })
    // an instance that no longer answers shows the age of its last read as an alert
    await expect(row(page, byId().edge.name).locator('[data-read] .t-bad')).toBeVisible()
    await expect(row(page, byId().prod.name).locator('[data-read] .muted')).toBeVisible()
  } finally {
    await context.close()
  }
})

test('grouping switches', async ({ browser, baseURL }) => {
  const { context, page } = await pageAs(browser, baseURL, 'fleet_viewer')
  try {
    await page.goto('/instances')
    await expect(page.locator('[data-instance]')).toHaveCount(12)
    expect(await groupLines(page)).toEqual(['Production · 8', 'Staging · 1', 'Lab · 2', 'Edge · 1'])
    await page.locator('[data-grouping="client"]').click()
    await expect(page).toHaveURL(/group=client/)
    await expect.poll(() => groupLines(page)).toEqual(['client:a · 2', 'client:b · 1', 'Other · 9'])
    await page.locator('[data-grouping="flat"]').click()
    await expect(page.locator('tbody tr.grp')).toHaveCount(0)
    await expect(page.locator('[data-instance]')).toHaveCount(12)
    await page.locator('[data-grouping="env"]').click()
    await expect(page.locator('tbody tr.grp')).toHaveCount(4)
  } finally {
    await context.close()
  }
})

test('detail of the unreachable instance shows aged values', async ({ browser, baseURL }) => {
  const { context, page } = await pageAs(browser, baseURL, 'fleet_viewer')
  try {
    await page.goto(`/instances/${fleet().ids.edge}`)
    await expect(page.locator('h1 [data-state]')).toHaveAttribute('data-state', 'down')
    const banner = page.locator('[data-banner="kept"]')
    await expect(banner).toBeVisible()
    await expect(banner).toContainText(/The values below \(version, mode, nodes\) are the last ones read, \d+ (s|min) ago\. No verdict rests on them/)
    // the values of the last answer, under that banner
    const identity = page.locator('[data-card="identity"]')
    await expect(identity).toContainText('3.3')
    await expect(identity).toContainText('Container')
    await expect(page.locator('[data-card="posture"] [data-dimension="availability"] [data-verdict]')).toHaveAttribute('data-verdict', 'bad')
    await expect(page.locator('[data-card="posture"] [data-dimension="backup"] [data-verdict]')).toHaveAttribute('data-verdict', 'na')
  } finally {
    await context.close()
  }
})

test('poll now refreshes the read time', async ({ browser, baseURL }) => {
  const { context, page } = await pageAs(browser, baseURL, 'fleet_operator')
  try {
    await page.goto(`/instances/${fleet().ids.cladr}`)
    const read = page.locator('[data-last-poll]')
    await expect(read).toBeVisible()
    const before = await read.getAttribute('data-last-poll')
    const poll = page.locator('[data-poll]')
    // the limit of one request per 10 s may refuse a click: the button says it, and a later click passes
    await expect(async () => {
      await expect(poll).toBeEnabled()
      await poll.click()
      await expect(poll).toBeEnabled({ timeout: 30000 })
      expect(await read.getAttribute('data-last-poll')).not.toBe(before)
    }).toPass({ timeout: 90000 })
    // a viewer has no such button
    const viewer = await pageAs(browser, baseURL, 'fleet_viewer')
    await viewer.page.goto(`/instances/${fleet().ids.cladr}`)
    await expect(viewer.page.locator('[data-last-poll]')).toBeVisible()
    await expect(viewer.page.locator('[data-poll]')).toHaveCount(0)
    await viewer.context.close()
  } finally {
    await context.close()
  }
})

test('an out-of-scope identifier shows not found', async ({ browser, baseURL }) => {
  const { context, page } = await pageAs(browser, baseURL, 'fleet_operator')
  try {
    const { ids } = fleet()
    // in the operator's scope: the page opens
    await page.goto(`/instances/${ids.cla}`)
    await expect(page.locator('[data-card="posture"]')).toBeVisible()
    // outside it, an identifier that exists and one that does not give the very same page
    await page.goto(`/instances/${ids.prod}`)
    await expect(page.locator('#view .empty[role="alert"]')).toBeVisible()
    await expect(page.locator('[data-card]')).toHaveCount(0)
    const outside = await page.locator('#view').innerHTML()
    expect(outside).not.toContain(byId().prod.name)
    await page.goto('/instances/999999')
    await expect(page.locator('#view .empty[role="alert"]')).toBeVisible()
    expect(await page.locator('#view').innerHTML()).toBe(outside)
  } finally {
    await context.close()
  }
})

test('export downloads a CSV of the scope', async ({ browser, baseURL }) => {
  const { context, page } = await pageAs(browser, baseURL, 'fleet_operator')
  try {
    await page.goto('/instances')
    await expect(page.locator('[data-instance]')).toHaveCount(2)
    const [download] = await Promise.all([page.waitForEvent('download'), page.locator('[data-export]').click()])
    expect(download.suggestedFilename()).toMatch(/^instances-\d{8}-\d{6}\.csv$/)
    const lines = readFileSync(await download.path(), 'utf8').trim().split(/\r?\n/)
    expect(lines[0].split(',').slice(0, 3)).toEqual(['id', 'name', 'url'])
    // the scope's two instances, by their identifier (first column)
    const { ids } = fleet()
    expect(lines.slice(1).map((l) => Number(l.split(',')[0])).sort()).toEqual([ids.cla, ids.cladr].sort())
    // no key in the export, its prefix at most
    expect(lines.join('\n')).not.toMatch(/ucm_ak_[0-9A-Za-z]{20,}/)
  } finally {
    await context.close()
  }
})
