import { existsSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { randomBytes } from 'node:crypto'
import { expect } from '@playwright/test'
import { apiContext, call, collectorNotStarted, freshContext, passwordStep, signIn } from './real.js'

// The fake instances scripts/ci/e2e.sh starts beside the real console (serve_with_seam): their manifest, and
// the control channel that changes one while the console runs. Each test takes instances of its own.

/** The fake instance `n` (1 to 12): name, url, api_key, sha256 (certificate), spki_sha256 (public key). */
export function fake(n) {
  const all = JSON.parse(readFileSync(process.env.CONSOLE_E2E_MANIFEST, 'utf8'))
  const name = `enroll-${String(n).padStart(2, '0')}.example.com`
  if (!all[name]) throw new Error(`no fake instance ${name}`)
  return { name, ...all[name] }
}

/** One command of the control channel (`new-cert NAME`, `scopes NAME a,b`, `identity NAME ID`, `auth-count NAME`). */
export async function control(command) {
  const dir = process.env.CONSOLE_E2E_CONTROL
  const id = randomBytes(6).toString('hex')
  const part = path.join(dir, `${id}.w`)
  writeFileSync(part, `${command}\n`)
  renameSync(part, path.join(dir, `${id}.req`))
  const done = path.join(dir, `${id}.done`)
  for (let i = 0; i < 100 && !existsSync(done); i += 1) await new Promise((r) => setTimeout(r, 100))
  const answer = readFileSync(done, 'utf8').trim()
  expect(answer, command).toMatch(/^ok\b/)
  return answer.split(/\s+/).slice(1)
}

/** The number of requests that carried the key, so far, at a fake instance. */
export async function authenticatedRequests(instance) {
  const [n] = await control(`auth-count ${instance.name}`)
  return Number(n)
}

/** A SHA-256 as the wizard and the instance show it. */
export const pairs = (hex) => hex.toUpperCase().match(/.{2}/g).join(':')

/** A signed-in administrator in a browser of their own, on the fleet page. */
export async function adminPage(browser, account) {
  const here = await freshContext(browser)
  await collectorNotStarted(here.context)
  await signIn(here.page, account, { backup: true })
  await expect(here.page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  return here
}

/** Adds `instance` by the API with a fresh code (a backup code of `account`). */
export async function addByApi(baseURL, account, instance, { name = instance.name, labels = [] } = {}) {
  const api = await apiContext(baseURL)
  try {
    let { csrf } = await passwordStep(api, account)
    ;({ csrf } = await call(api, 'POST', '/auth/second-factor', { data: { code: account.backupCodes.shift() }, csrf }))
    const { data } = await call(api, 'POST', '/instances', {
      data: { name, url: instance.url, api_key: instance.api_key, trust: { mode: 'pin' }, fingerprint: instance.sha256, labels },
      csrf,
      code: account.backupCodes.shift(),
    })
    return data
  } finally {
    await api.dispose()
  }
}
