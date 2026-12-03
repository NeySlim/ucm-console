import { mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { request as playwrightRequest } from '@playwright/test'
import { apiContext, call, freshAddress, passwordStep, signedInState, stepNow, totpAt } from './real.js'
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

/**
 * A TOTP code of `role` at a step later than any taken through this file: the console accepts each step once and
 * in order, so the step is claimed under the lock, then the code waits until the console's window holds it.
 */
export async function totpCode(role) {
  const { step, secret } = locked(() => {
    const all = JSON.parse(readFileSync(FILE(), 'utf8'))
    const mine = all.accounts[role]
    mine.lastStep = Math.max(stepNow(), (mine.lastStep ?? -1) + 1)
    writeFileSync(FILE(), JSON.stringify(all))
    return { step: mine.lastStep, secret: mine.secret }
  })
  while (stepNow() < step - 1) await new Promise((r) => setTimeout(r, 500))
  return totpAt(secret, step)
}

/** A signed-in session of `role` by its TOTP (no backup code spent), whose cookies other contexts can take. */
export async function totpState(baseURL, role) {
  const api = await apiContext(baseURL)
  try {
    const { csrf } = await passwordStep(api, fleet().accounts[role])
    await call(api, 'POST', '/auth/second-factor', { data: { code: await totpCode(role) }, csrf })
    return await api.storageState()
  } finally {
    await api.dispose()
  }
}

/** An API session `{ api, csrf }` on the cookies of `state` (from totpState), from an address of its own. */
export async function stateSession(baseURL, state) {
  const api = await playwrightRequest.newContext({ baseURL, storageState: state, ignoreHTTPSErrors: true, extraHTTPHeaders: { 'X-Forwarded-For': freshAddress() } })
  const { data } = await call(api, 'GET', '/auth/session')
  return { api, csrf: data.csrf_token }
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
