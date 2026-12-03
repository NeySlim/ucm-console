import { readFile } from 'node:fs/promises'
import { expect, test } from '@playwright/test'
import { collectorNotStarted, enrolledOperator, freshContext, signIn } from './support/real.js'
import { adminApi, createByApi, unique } from './support/admin.js'

// The real console (scripts/ci/e2e.sh): the audit log of an administrator's work. The first test makes the
// changes then reads them back; the tests of this file run in order, on the same account.
test.describe.configure({ mode: 'serial' })

let admin
let created

/** An administrator who creates an operator, changes their scope, then sends a code the server refuses. */
async function changes(baseURL) {
  admin = await enrolledOperator(baseURL)
  const session = await adminApi(baseURL, admin)
  created = await createByApi(session, admin, { username: unique('audited'), scope: { kind: 'labels', values: ['env:audited'] } })
  // a change of scope, then a code the server refuses
  const res = await session.api.fetch(`/api/v1/operators/${created.id}/scope`, {
    method: 'PUT',
    data: { kind: 'all', values: [] },
    headers: { 'X-CSRF-Token': session.csrf, 'X-Fresh-Code': admin.backupCodes.shift() },
  })
  expect(res.ok()).toBeTruthy()
  const refused = await session.api.fetch(`/api/v1/operators/${created.id}/reset-second-factor`, {
    method: 'POST',
    headers: { 'X-CSRF-Token': res.headers()['x-csrf-token'] || session.csrf, 'X-Fresh-Code': '000000' },
  })
  expect(refused.status()).toBe(403)
  await session.api.dispose()
}

async function auditPage(browser) {
  const session = await freshContext(browser, { acceptDownloads: true })
  await collectorNotStarted(session.context)
  await signIn(session.page, admin, { backup: true })
  await expect(session.page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  await session.page.goto('/audit')
  await expect(session.page.getByRole('heading', { level: 1, name: 'Audit log' })).toBeVisible()
  return session
}

test('the actions of the previous tests appear, chain verified', async ({ browser }, testInfo) => {
  await changes(testInfo.project.use.baseURL)
  const { context, page } = await auditPage(browser)
  await page.getByRole('searchbox', { name: 'Operator, action, instance…' }).fill(created.username)
  const created_ = page.getByRole('row').filter({ hasText: 'Operator created' })
  await expect(created_).toHaveCount(1)
  await expect(created_).toContainText(created.username)
  await expect(created_).toContainText('Succeeded')

  // the scope change names the operator by id: found by its action
  await page.getByRole('searchbox', { name: 'Operator, action, instance…' }).fill('')
  await page.getByRole('combobox', { name: 'Action' }).selectOption('scope_changed')
  await expect(page.getByRole('row').filter({ hasText: created.username }).first()).toContainText('Scope changed')
  await page.getByRole('combobox', { name: 'Action' }).selectOption('step_up_failed')
  await expect(page.getByRole('row').nth(1)).toContainText('Refused')

  await page.getByRole('combobox', { name: 'Action' }).selectOption('')
  await page.getByRole('button', { name: 'Verify the chain' }).click()
  await expect(page.getByRole('status').filter({ hasText: /^Chain intact: \d+ entries verified\.$/ })).toBeVisible()
  await expect(page.getByText('Chain verified up to the last entry.')).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)

  // one entry, read as text: this test's own, since other specs create operators on the same console meanwhile
  await page.getByRole('row').filter({ hasText: 'Operator created' }).filter({ hasText: created.username }).getByRole('button').click()
  const detail = page.getByRole('dialog', { name: /Operator created$/ })
  await expect(detail).toContainText('Chain hash')
  await expect(detail.locator('pre')).toContainText(created.username)
  await context.close()
})

test('export downloads the entries', async ({ browser }) => {
  const { context, page } = await auditPage(browser)
  const [csv] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', { name: 'Export the log' }).click()])
  const text = await readFile(await csv.path(), 'utf8')
  expect(text.split('\n')[0].trim()).toBe('rank,at,actor,role,address,user_agent,action,result,instance_id,instance_name,details,prev_hash,hash')
  expect(text).toContain(created.username)
  expect(text).toContain('audit_exported')

  const [json] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', { name: 'JSON' }).click()])
  const doc = JSON.parse(await readFile(await json.path(), 'utf8'))
  expect(doc.entries.some((e) => e.action === 'operator_created' && JSON.stringify(e.details).includes(created.username))).toBe(true)
  await context.close()
})
