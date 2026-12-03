import { expect, test } from '@playwright/test'
import { createByApi, enrol, adminApi } from './support/admin.js'
import { account, adminSession, change, fleet, fleetData, signedInContext, stateOf, waitRound } from './support/fleet.js'
import { freshAddress } from './support/real.js'

// The real console in front of the simulated fleet (mode `fleet` of scripts/ci/e2e.sh): twelve fake instances
// enrolled by the API and read by the collector. The tests of this file run one after the other and put back
// what they change.

const byId = () => Object.fromEntries(fleetData().instances.map((e) => [e.id, e]))

test('the collector reads the twelve instances into their states', async ({ baseURL }) => {
  const session = await adminSession(baseURL)
  try {
    const { ids } = fleet()
    expect(Object.keys(ids)).toHaveLength(12)
    for (const [key, entry] of Object.entries(byId())) {
      const state = await stateOf(session, ids[key])
      expect(state.state, `${entry.name}`).toBe(entry.expected_state)
    }
    // the kept answer of the late-node cluster names its node
    const lab = (await stateOf(session, ids.lab)).data
    expect(lab.mode.nodes.filter((n) => n.stale)).toHaveLength(1)
  } finally {
    await session.api.dispose()
  }
})

test('stopping one instance turns it unreachable within three rounds', async ({ baseURL }) => {
  const session = await adminSession(baseURL)
  const entry = byId().branch
  const id = fleet().ids.branch
  try {
    expect((await stateOf(session, id)).state).toBe('up')
    await change(entry.host, 'stop')
    for (let round = 1; round <= 3; round += 1) await waitRound(session, id)
    expect((await stateOf(session, id)).state).toBe('down')
  } finally {
    await change(entry.host, 'start')
  }
  try {
    await waitRound(session, id)
    expect((await stateOf(session, id)).state).toBe('up')
  } finally {
    await session.api.dispose()
  }
})

test('the scoped operator lists the two client A instances only', async ({ browser, baseURL }) => {
  const { context, page } = await signedInContext(browser, baseURL, 'fleet_operator')
  try {
    await page.goto('/instances')
    await expect(page.locator('[data-instance]')).toHaveCount(2)
    const names = await page.locator('[data-instance]').evaluateAll((items) => items.map((i) => i.dataset.instance).sort())
    expect(names).toEqual(['Client A', 'Client A, recovery site'])
    // one label: it is the scope, with no head entry above it
    const scope = page.getByRole('button', { name: /Scope/ })
    await expect(scope).toContainText('client:a')
    await scope.click()
    await expect(page.locator('.scope-menu button')).toHaveCount(1)
    await expect(page.locator('.scope-menu')).not.toContainText('My whole scope')
  } finally {
    await context.close()
  }
})

test('an operator of two labels sees both by default, then one', async ({ browser, baseURL }) => {
  const admin = await adminSession(baseURL)
  const made = await createByApi(admin, account('admin'), { role: 'fleet_viewer', scope: { kind: 'labels', values: ['client:a', 'client:b'] } })
  await admin.api.dispose()
  const viewer = await adminApi(baseURL, await enrol(baseURL, made))
  const state = await viewer.api.storageState()
  await viewer.api.dispose()
  const context = await browser.newContext({ storageState: state, extraHTTPHeaders: { 'X-Forwarded-For': freshAddress() } })
  const page = await context.newPage()
  const names = () => page.locator('[data-instance]').evaluateAll((items) => items.map((i) => i.dataset.instance).sort())
  try {
    await page.goto('/instances')
    const scope = page.getByRole('button', { name: /Scope/ })
    await expect(scope).toContainText('My whole scope')
    await expect(scope.locator('.cnt')).toHaveText('3')
    await expect(page.locator('[data-instance]')).toHaveCount(3)
    expect(await names()).toEqual(['Client A', 'Client A, recovery site', 'Client B'])
    await scope.click()
    await page.locator('.scope-menu').getByRole('button', { name: /client:b/ }).click()
    await expect(page.locator('[data-instance]')).toHaveCount(1)
    expect(await names()).toEqual(['Client B'])
  } finally {
    await context.close()
  }
})
