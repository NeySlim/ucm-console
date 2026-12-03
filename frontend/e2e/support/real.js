import { execFileSync } from 'node:child_process'
import { createHmac, randomBytes } from 'node:crypto'
import { expect, request as playwrightRequest } from '@playwright/test'

// The real console started by scripts/ci/e2e.sh. Each test starts from nothing of another test: its own
// accounts (created by the CLI, as an administrator would) and its own client address (X-Forwarded-For,
// read because e2e.sh trusts 127.0.0.1 as a proxy), so no lockout, rate limit or spent code crosses tests.

const B32 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
export const PASSWORD = 'a passphrase chosen at first sign-in'

/** A client address of the benchmark range (RFC 2544) that no other test uses. */
export function freshAddress() {
  const [a, b] = randomBytes(2)
  return `198.18.${a}.${b === 0 ? 1 : b}`
}

/** A browser context of this test: its own address, cookies and pages. */
export async function freshContext(browser, options = {}) {
  const address = freshAddress()
  const context = await browser.newContext({ ...options, extraHTTPHeaders: { 'X-Forwarded-For': address } })
  return { context, page: await context.newPage(), address }
}

/** An RFC 6238 code (SHA-1, 6 digits, 30 s) of a base32 secret at a time step. */
export function totpAt(secret, step) {
  let bits = ''
  for (const c of secret.replace(/[\s=]/g, '').toUpperCase()) bits += B32.indexOf(c).toString(2).padStart(5, '0')
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)))
  const message = Buffer.alloc(8)
  message.writeBigUInt64BE(BigInt(step))
  const h = createHmac('sha1', key).update(message).digest()
  const o = h[19] & 15
  const n = (((h[o] & 127) << 24) | (h[o + 1] << 16) | (h[o + 2] << 8) | h[o + 3]) % 1000000
  return String(n).padStart(6, '0')
}

export const stepNow = () => Math.floor(Date.now() / 30000)

/**
 * A code of a step later than any the account used (the console takes one step either side of now):
 * the next step when it is already acceptable, else after waiting for it.
 */
export async function nextCode(account) {
  const step = Math.max(stepNow(), (account.lastStep ?? -1) + 1)
  while (stepNow() < step - 1) await new Promise((r) => setTimeout(r, 500))
  account.lastStep = step
  return totpAt(account.secret, step)
}

/** A new console_admin with a temporary password, made by `python -m ucm_console create-admin`. */
export function createOperator(prefix = 'e2e') {
  const username = `${prefix}-${Date.now().toString(36)}-${randomBytes(3).toString('hex')}`
  const out = execFileSync(process.env.CONSOLE_E2E_PYTHON || 'python3', ['-m', 'ucm_console', 'create-admin', '--username', username, '--display-name', 'Dana Martin'], {
    cwd: process.env.CONSOLE_E2E_BACKEND,
    env: process.env,
    encoding: 'utf8',
    stdio: ['ignore', 'pipe', 'ignore'],
  })
  const password = out.match(/\(shown once\): (\S+)/)?.[1]
  if (!password) throw new Error('create-admin gave no temporary password')
  return { username, password }
}

/** A request context of its own address, outside any browser. */
export async function apiContext(baseURL, address = freshAddress()) {
  return playwrightRequest.newContext({ baseURL, ignoreHTTPSErrors: true, extraHTTPHeaders: { 'X-Forwarded-For': address } })
}

export async function call(api, method, path, { data, csrf, code } = {}) {
  const headers = {}
  if (csrf) headers['X-CSRF-Token'] = csrf
  if (code) headers['X-Fresh-Code'] = code
  const res = await api.fetch(`/api/v1${path}`, { method, data, headers })
  const body = await res.json().catch(() => null)
  expect(res.ok(), `${method} ${path}: ${res.status()} ${JSON.stringify(body?.error)}`).toBeTruthy()
  return { data: body?.data, csrf: res.headers()['x-csrf-token'] || csrf }
}

/** Signs in with the password through `api` (a request context, or a browser context's `request`). */
export async function passwordStep(api, account) {
  return call(api, 'POST', '/auth/login', { data: { username: account.username, password: account.password } })
}

/** Takes a new account through its first access by the API: own password, second factor, backup codes. */
export async function enrolledOperator(baseURL) {
  const account = createOperator()
  const api = await apiContext(baseURL)
  try {
    let { csrf } = await passwordStep(api, account)
    ;({ csrf } = await call(api, 'POST', '/auth/enroll/password', { data: { new_password: PASSWORD }, csrf }))
    account.password = PASSWORD
    const { data: secret, csrf: c2 } = await call(api, 'POST', '/auth/enroll/totp', { csrf })
    account.secret = secret.secret
    const { data } = await call(api, 'POST', '/auth/enroll/totp/confirm', { data: { code: await nextCode(account) }, csrf: c2 })
    account.backupCodes = data.backup_codes
    return account
  } finally {
    await api.dispose()
  }
}

/** A signed-in session of `account` whose cookies can be given to other contexts; signed in with a backup code. */
export async function signedInState(baseURL, account) {
  const api = await apiContext(baseURL)
  try {
    const { csrf } = await passwordStep(api, account)
    await call(api, 'POST', '/auth/second-factor', { data: { code: account.backupCodes.shift() }, csrf })
    return await api.storageState()
  } finally {
    await api.dispose()
  }
}

/**
 * Gives `context` the session `api` holds (cookies only: the page reads its CSRF token from the session)
 * and the same client address.
 */
export async function shareSession(context, api, address) {
  await context.addCookies((await api.storageState()).cookies)
  if (address) await context.setExtraHTTPHeaders({ 'X-Forwarded-For': address })
}

/** Signs in through the interface: password, then a TOTP code or, with `backup`, a backup code. */
export async function signIn(page, account, { backup = false, url = '/sign-in' } = {}) {
  await page.goto(url)
  await page.getByLabel('Username').fill(account.username)
  await page.getByLabel('Password', { exact: true }).fill(account.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Second factor' })).toBeVisible()
  if (backup) {
    await page.getByRole('button', { name: 'Use a backup code' }).click()
    await page.getByLabel('Backup code').fill(account.backupCodes.shift())
    await page.getByRole('button', { name: 'Verify' }).click()
  } else {
    // the sixth digit sends the code
    await page.getByLabel('Verification code').fill(await nextCode(account))
  }
}

/** Signs out through the account menu. */
export async function signOut(page) {
  await page.getByRole('button', { name: /^Account:/ }).click()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/sign-in\?reason=signed-out$/)
}

/** The collector's route comes with the collector's lot: until the console serves it, it reads as not started. */
export async function collectorNotStarted(target) {
  await target.route('**/api/v1/collector**', async (route) => {
    const res = await route.fetch()
    if (res.status() !== 404) return route.fulfill({ response: res })
    return route.fulfill({ status: 200, contentType: 'application/json', body: '{"data":null}' })
  })
}
