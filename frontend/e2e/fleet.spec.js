import { expect, test } from '@playwright/test'
import { adminSession, change, fleet, fleetData, signedInContext, stateOf, waitRound } from './support/fleet.js'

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
    await expect(page.locator('li[data-instance]')).toHaveCount(2)
    const names = await page.locator('li[data-instance]').evaluateAll((items) => items.map((i) => i.dataset.instance).sort())
    expect(names).toEqual(['Client A', 'Client A, recovery site'])
  } finally {
    await context.close()
  }
})
