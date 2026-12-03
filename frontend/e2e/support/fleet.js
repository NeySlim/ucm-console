import { mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { apiContext, call, freshAddress, passwordStep, signedInState } from './real.js'
import { control } from './enroll.js'

// The simulated fleet scripts/ci/e2e.sh enrols in `fleet` mode (e2e/fleet): the accounts it made, the
// instances by their ids, and what a spec does with them. Specs run in several processes: a backup code is
// claimed under a lock, so none is used twice.

const FILE = () => process.env.CONSOLE_E2E_FLEET
const FLEET_JSON = new URL('../fleet/fleet.json', import.meta.url)

export const fleetData = () => JSON.parse(readFileSync(FLEET_JSON, 'utf8'))

function locked(fn) {
  const lock = `${FILE()}.lock`
  for (let i = 0; ; i += 1) {
    try {
      mkdirSync(lock)
      break
    } catch (e) {
      if (e.code !== 'EEXIST' || i > 600) throw e
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 50)
    }
  }
  try {
    return fn()
  } finally {
    rmSync(lock, { recursive: true })
  }
}

/** `{ ids: { prod: 1, ... }, accounts: { admin, fleet_operator, fleet_viewer } }`, as enroll.py wrote it. */
export const fleet = () => JSON.parse(readFileSync(FILE(), 'utf8'))

/** The account of `role` (admin, fleet_operator, fleet_viewer) holding one backup code nobody else has. */
export function account(role) {
  return locked(() => {
    const all = JSON.parse(readFileSync(FILE(), 'utf8'))
    const mine = all.accounts[role]
    if (!mine.backupCodes.length) throw new Error(`no backup code left for ${role}`)
    const code = mine.backupCodes.shift()
    writeFileSync(FILE(), JSON.stringify(all))
    return { ...mine, backupCodes: [code] }
  })
}

/** A browser context of `role`, signed in by the API, on its own client address, with the page opened. */
export async function signedInContext(browser, baseURL, role) {
  const state = await signedInState(baseURL, account(role))
  const context = await browser.newContext({ storageState: state, extraHTTPHeaders: { 'X-Forwarded-For': freshAddress() } })
  return { context, page: await context.newPage() }
}

/** An administrator's API session: `{ api, csrf }`, one backup code spent on it. */
export async function adminSession(baseURL) {
  const api = await apiContext(baseURL)
  const me = account('admin')
  let { csrf } = await passwordStep(api, me)
  ;({ csrf } = await call(api, 'POST', '/auth/second-factor', { data: { code: me.backupCodes[0] }, csrf }))
  return { api, csrf }
}

export async function stateOf(session, id) {
  return (await call(session.api, 'GET', `/instances/${id}/state`)).data
}

/** Waits for one pass of the collector over instance `id`, asked through the API (a poll now). */
export async function waitRound(session, id) {
  const before = (await stateOf(session, id)).last_poll_at
  for (let i = 0; i < 90; i += 1) {
    const res = await session.api.fetch(`/api/v1/instances/${id}/poll`, { method: 'POST', headers: { 'X-CSRF-Token': session.csrf } })
    if (![202, 429].includes(res.status())) throw new Error(`poll ${id}: ${res.status()}`)
    for (let j = 0; j < 5; j += 1) {
      await new Promise((r) => setTimeout(r, 1000))
      if ((await stateOf(session, id)).last_poll_at !== before) return
    }
  }
  throw new Error(`no pass of the collector over instance ${id}`)
}

/** One command to the fake instance of `host` (`stop`, `start`, `new-cert`, `mode MODE`; e2e/fleet/serve.py). */
export const change = (host, command, ...args) => control([command, host, ...args].join(' '))
