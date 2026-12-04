import { execFileSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import path from 'node:path'
import { expect } from '@playwright/test'
import { apiContext, call, collectorNotStarted, freshAddress, nextCode, passwordStep, PASSWORD } from './real.js'
import { contextFor, noHorizontalOverflow, shotDir, shotName, watchErrors } from './shots.js'

// Helpers of the admin and audit specs on the real console (scripts/ci/e2e.sh).

export const unique = (prefix) => `${prefix}-${Date.now().toString(36)}-${randomBytes(2).toString('hex')}`

/**
 * Instances written straight into the console's base, as a fixture: no UCM answers behind them and the
 * collector never reads them; they only give scopes something to hold. Returns their ids by name.
 */
export function seedInstances(instances) {
  const script = [
    'import json, sys, time',
    'from sqlalchemy import text',
    'from ucm_console import db',
    'from ucm_console.config import load_config',
    'from ucm_console.inventory import labels',
    'engine = db.make_engine(load_config().database_url)',
    'out = {}',
    'with engine.begin() as conn:',
    '    for item in json.loads(sys.argv[1]):',
    '        now = int(time.time())',
    '        ident = conn.execute(text("INSERT INTO instances (name, url, created_at, updated_at) VALUES (:n, :u, :t, :t) RETURNING id"), {"n": item["name"], "u": item["url"], "t": now}).scalar_one()',
    '        labels.set_instance_labels(conn, ident, item["labels"])',
    '        out[item["name"]] = ident',
    'print(json.dumps(out))',
  ].join('\n')
  const out = execFileSync(process.env.CONSOLE_E2E_PYTHON || 'python3', ['-c', script, JSON.stringify(instances)], {
    cwd: process.env.CONSOLE_E2E_BACKEND,
    env: process.env,
    encoding: 'utf8',
  })
  return JSON.parse(out)
}

/** An API context signed in as `account` with one of its backup codes; `csrf` goes with each write. */
export async function adminApi(baseURL, account) {
  const api = await apiContext(baseURL)
  let { csrf } = await passwordStep(api, account)
  ;({ csrf } = await call(api, 'POST', '/auth/second-factor', { data: { code: account.backupCodes.shift() }, csrf }))
  return { api, csrf }
}

/** Creates an operator by the API with a fresh code of `admin`; returns `{ id, username, password }`. */
export async function createByApi(session, admin, { username = unique('op'), displayName = username, role = 'fleet_viewer', scope = { kind: 'all', values: [] } } = {}) {
  const { data, csrf } = await call(session.api, 'POST', '/operators', {
    data: { username, display_name: displayName, role, ...(role === 'console_admin' ? {} : { scope }) },
    csrf: session.csrf,
    code: admin.backupCodes.shift(),
  })
  session.csrf = csrf
  return { id: data.operator.id, username, password: data.temporary_password }
}

/** Takes an account through its first access by the API: own password, second factor, backup codes. */
export async function enrol(baseURL, account) {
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

/** Confirms the open step-up dialog named `name` with `code`, and waits for it to close. */
export async function confirmStepUp(page, name, code) {
  const dialog = page.getByRole('dialog', { name })
  await dialog.getByLabel('Verification code').fill(code)
  await dialog.getByRole('button', { name: /^(Confirm|Create the operator)$/ }).click()
  await expect(dialog).toHaveCount(0)
}

/** Opens the inspector of the operator whose username is `username` on the Operators section. */
export async function inspect(page, username) {
  await page.getByRole('row').filter({ hasText: username }).getByRole('button').first().click()
  return page.getByRole('region').filter({ hasText: username })
}

/** Like shootGrid of support/shots.js, for some combinations of the grid only. */
export async function shootSome(browser, testInfo, combos, { screen, url, prepare, ready, mask }) {
  const files = []
  for (const c of combos) {
    const name = shotName(screen, c)
    const context = await contextFor(browser, c)
    if (prepare) await prepare(context, c)
    const page = await context.newPage()
    const errors = watchErrors(page)
    await page.goto(url)
    if (ready) await ready(page, c)
    await page.evaluate(() => document.fonts.ready)
    await noHorizontalOverflow(page, name)
    const file = path.join(shotDir(testInfo), name)
    await page.screenshot({ path: file, fullPage: true, mask: mask ? mask(page) : [] })
    expect(errors, `${name}: console errors`).toEqual([])
    files.push(file)
    await context.close()
  }
  return files
}

/** What a capture's context needs: the shared session's cookies, an address of its own, no collector. */
export const sharedSession = (state) => async (context) => {
  await context.addCookies(state.cookies)
  await context.setExtraHTTPHeaders({ 'X-Forwarded-For': freshAddress() })
  await collectorNotStarted(context)
}

/**
 * Waits for `check(page)`; once, after a reload. The e2e console has been seen leaving a request of a reused
 * TLS connection unanswered until the browser closed it: a capture must not depend on that.
 */
export const settled = (check) => async (page, c) => {
  try {
    await check(page, c, 8000)
  } catch {
    await page.reload()
    await check(page, c, 20000)
  }
}
