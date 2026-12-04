import { existsSync, readFileSync, readdirSync, renameSync, writeFileSync } from 'node:fs'
import https from 'node:https'
import { expect } from '@playwright/test'
import { PASSWORD, stepNow, totpAt } from '../support/real.js'

// What the journey needs of the bench (scripts/ci/bench.sh): the instances and the keys the seed made, the command
// channel that stops and starts an instance, and the instance's own API for what the console never does.

const read = (path) => JSON.parse(readFileSync(path, 'utf8'))

let cache
/** `{ instances, seed }`: BENCH_INSTANCES and the seed file of the run. */
export function bench() {
  cache ??= { instances: JSON.parse(process.env.BENCH_INSTANCES), seed: read(process.env.BENCH_SEED || '/bench/seed.json') }
  return cache
}
export const urlOf = (name) => bench().instances[name].url
export const keyOf = (name, role) => {
  const made = bench().seed[name]?.keys?.[role]
  if (!made) throw new Error(`the seed made no ${role} key on ${name}`)
  return made.key
}
/** The certificate fingerprint the seed read on the instance, in the form the wizard shows it. */
export const fingerprintOf = (name) => bench().seed[name].fingerprint.toUpperCase().match(/.{2}/g).join(':')

/** One command of the bench's channel (`stop NAME`, `start NAME`); resolves when the pilot answered `ok`. */
export async function channel(verb, name) {
  const dir = process.env.BENCH_CHANNEL || '/channel'
  const taken = readdirSync(dir).map((f) => /^\.?(\d{1,9})\.(req|done)(\.tmp)?$/.exec(f)).filter(Boolean).map((m) => Number(m[1]))
  const n = Math.max(0, ...taken) + 1
  const part = `${dir}/.${n}.req.tmp`
  writeFileSync(part, `${verb} ${name}\n`)
  renameSync(part, `${dir}/${n}.req`)
  const done = `${dir}/${n}.done`
  await expect.poll(() => existsSync(done), { message: `${verb} ${name}: the pilot answers`, timeout: 420000, intervals: [300] }).toBe(true)
  expect(readFileSync(done, 'utf8').trim(), `${verb} ${name}`).toBe('ok')
}

/** A request to an instance with a key of its own: `{ status, json }`. The bench's instances are self-signed. */
export function ucm(name, method, path, key, body) {
  const target = new URL(path, urlOf(name))
  const payload = body === undefined ? undefined : JSON.stringify(body)
  const headers = { Accept: 'application/json', 'X-API-Key': key, ...(payload ? { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(payload) } : {}) }
  return new Promise((resolve, reject) => {
    const req = https.request(target, { method, headers, rejectUnauthorized: false, timeout: 60000 }, (res) => {
      const chunks = []
      res.on('data', (c) => chunks.push(c))
      res.on('end', () => {
        let json = null
        try {
          json = JSON.parse(Buffer.concat(chunks).toString('utf8'))
        } catch {
          // not JSON: the status says enough
        }
        resolve({ status: res.statusCode, json })
      })
    })
    req.on('timeout', () => req.destroy(new Error(`${method} ${target.href}: timeout`)))
    req.on('error', reject)
    if (payload) req.write(payload)
    req.end()
  })
}

/** Whether the instance still takes the key: UCM before 3.5 answers 200 with `authenticated: false`, later ones 401. */
export async function keyOpens(name, key) {
  const { status, json } = await ucm(name, 'GET', '/api/v2/auth/verify', key)
  return status === 200 && json?.data?.authenticated === true
}

/** A manual backup on the instance, by its own API (the observer key), followed to its end. */
export async function backupRun(name) {
  const key = keyOf(name, 'observer')
  const first = await ucm(name, 'POST', '/api/v2/system/backup/create', key, { password: `Journey-backup-${Date.now()}-x9!` })
  expect([200, 201, 202], JSON.stringify(first.json)).toContain(first.status)
  const job = first.status === 202 ? first.json?.data?.job : null
  if (!job) return
  await expect
    .poll(async () => (await ucm(name, 'GET', `/api/v2/system/jobs/${job.id}`, key)).json?.data?.state, { timeout: 300000, intervals: [2000] })
    .toBe('succeeded')
}

/**
 * The first access of an account, through the interface: sign-in with the temporary password, own password, second
 * factor, backup codes. Returns `{ secret, codes }`.
 */
export async function firstAccess(page, username, temporary) {
  await page.goto('/sign-in')
  await page.getByLabel('Username').fill(username)
  await page.getByLabel('Password', { exact: true }).fill(temporary)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Choose your password' })).toBeVisible()
  await page.getByLabel('New password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Confirm' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Set up your second factor' })).toBeVisible()
  await expect(page.locator('code.secret')).toHaveAttribute('data-secret', /^[A-Z2-7]{16,}$/)
  const secret = await page.locator('code.secret').getAttribute('data-secret')
  await page.getByLabel('Verification code').fill(totpAt(secret, stepNow()))
  await page.getByRole('button', { name: 'Confirm' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Backup codes' })).toBeVisible()
  const codes = (await page.locator('.codes-list li').allTextContents()).map((c) => c.trim())
  expect(codes).toHaveLength(10)
  await page.getByLabel('I have saved my backup codes').check()
  await page.getByRole('button', { name: 'Continue to the console' }).click()
  await expect(page).toHaveURL('/overview')
  await expect(page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  return { secret, codes }
}

/** Seconds the console keeps between two "poll now" of one instance (backend/ucm_console/collector/routes.py). */
export const POLL_NOW_EVERY = 10

/** The browser console of `page`: each error with the path of the request it names, and the uncaught errors. */
export function watchRefusals(page) {
  const errors = []
  page.on('console', (m) => {
    if (m.type() !== 'error') return
    const url = m.location().url
    errors.push(url ? `${m.text()} @ ${new URL(url).pathname}` : m.text())
  })
  page.on('pageerror', (e) => errors.push(String(e)))
  return errors
}

// The only refusal the journey provokes on purpose: the add wizard's 400 for a key that reaches too much (step 4).
// Anything else on the console (another status or path, an uncaught error, a policy violation) fails the journey.
const REFUSAL = /^Failed to load resource: the server responded with a status of 400\b.* @ \/api\/v1\/instances$/
export const unexpected = (errors) => errors.filter((e) => !REFUSAL.test(e))
