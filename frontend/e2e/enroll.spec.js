import { randomBytes } from 'node:crypto'
import { expect, test } from '@playwright/test'
import { apiContext, call, enrolledOperator, freshContext, passwordStep, PASSWORD, nextCode, signIn, collectorNotStarted } from './support/real.js'
import { addByApi, adminPage, authenticatedRequests, control, fake, pairs } from './support/enroll.js'

// The real console and its fake instances (scripts/ci/e2e.sh): the add wizard and the boxes of an instance.
// Each test takes fake instances of its own (support/enroll.js); a fresh code is one of the backup codes.

const CONFIRM = 'I compared the fingerprint with the instance’s and they match'

/** Steps 1 and 2 of the wizard on `instance`, the fingerprint compared with the one the instance shows. */
async function toKey(page, instance, { name = '', labels = '' } = {}) {
  await page.goto('/instances/add')
  const dialog = page.getByRole('dialog', { name: 'Add an instance' })
  if (name) await dialog.getByLabel('Name').fill(name)
  await dialog.getByLabel('Address').fill(instance.url)
  if (labels) await dialog.getByLabel('Labels').fill(labels)
  await dialog.getByRole('button', { name: 'Connect' }).click()
  await expect(dialog.getByText('Step 2 of 3')).toBeVisible()
  // out of band: the fingerprint the instance shows is the one the wizard shows, in full
  await expect(dialog.locator('[data-fingerprint]')).toHaveText(pairs(instance.sha256))
  await expect(dialog.getByRole('button', { name: 'Next' })).toBeDisabled()
  await dialog.getByLabel(CONFIRM).check()
  await dialog.getByRole('button', { name: 'Next' }).click()
  await expect(dialog.getByText('Step 3 of 3')).toBeVisible()
  return dialog
}

/** The page of the instance `name`, opened from the list as an operator would. */
async function openInstance(page, name) {
  await page.goto('/instances')
  await page.locator(`[data-instance="${name}"]`).click()
  await expect(page.getByRole('heading', { level: 1, name: new RegExp(`^${name}`) })).toBeVisible()
}

/** One entry of the instance page's More menu. */
async function moreAction(page, name, item) {
  await page.getByRole('button', { name: `More actions for ${name}` }).click()
  await page.getByRole('menuitem', { name: item }).click()
}

async function submitKey(dialog, instance, account) {
  await dialog.getByLabel('API key').fill(instance.api_key)
  await dialog.getByLabel('Verification code').fill(account.backupCodes.shift())
  await dialog.getByRole('button', { name: 'Add the instance' }).click()
}

test('adds an instance through the three steps', async ({ browser }, testInfo) => {
  const account = await enrolledOperator(testInfo.project.use.baseURL)
  const instance = fake(1)
  const { context, page } = await adminPage(browser, account)
  await page.goto('/instances')
  // the entry of the page's head (an empty list offers a second one)
  await page.locator('[data-add]').click()
  await expect(page).toHaveURL(/\/instances\/add$/)
  // before the key: nothing authenticated has reached the instance
  const dialog = await toKey(page, instance, { name: 'Branch office 2', labels: 'production, site:lyon' })
  expect(await authenticatedRequests(instance)).toBe(0)
  await submitKey(dialog, instance, account)
  await expect(page.getByText('Branch office 2 was added. Its first poll is under way.')).toBeVisible()
  await expect(dialog.getByText('The console read the state and the key of the instance.')).toBeVisible()
  await expect(dialog.getByText(/^UCM 3\.4, Single node, instance ID [0-9a-f]{32}$/)).toBeVisible()
  await expect(dialog.getByText('Scopes: read:instance')).toBeVisible()
  await expect(dialog.getByText(/^The key accepts any source address\./)).toBeVisible()
  expect(await authenticatedRequests(instance)).toBeGreaterThan(0)
  await dialog.getByRole('button', { name: 'Close the window' }).click()
  await expect(page).toHaveURL(/\/instances$/)
  // the list shows the host under the name
  await expect(page.getByRole('row').filter({ has: page.locator('[data-instance="Branch office 2"]') })).toContainText(new URL(instance.url).host)
  await context.close()
})

test('a key that is too wide is refused with its scopes named', async ({ browser }, testInfo) => {
  const account = await enrolledOperator(testInfo.project.use.baseURL)
  const instance = fake(2)
  await control(`scopes ${instance.name} read:instance,write:apikeys,admin:*`)
  const { context, page } = await adminPage(browser, account)
  const dialog = await toKey(page, instance)
  await submitKey(dialog, instance, account)
  await expect(dialog.getByRole('alert')).toHaveText('This key carries more than the console needs (write:apikeys, admin:*). Create a key with read:instance alone, or with the Instance management (fleet console) preset if the console starts backups and updates.')
  await expect(dialog.getByRole('button', { name: 'Add the instance' })).toBeDisabled()
  await page.goto('/instances')
  await expect(page.locator(`[data-instance]`)).toHaveCount(0)
  await context.close()
})

test('a wrong fingerprint stops before the key', async ({ browser }, testInfo) => {
  const account = await enrolledOperator(testInfo.project.use.baseURL)
  const instance = fake(3)
  const { context, page } = await adminPage(browser, account)
  const dialog = await toKey(page, instance)
  // the instance presents another certificate between the comparison and the add
  const [newFingerprint] = await control(`new-cert ${instance.name}`)
  await submitKey(dialog, instance, account)
  await expect(dialog.getByText(/^The instance now presents another certificate than the one you confirmed\./)).toBeVisible()
  await expect(dialog.getByText('Step 2 of 3')).toBeVisible()
  await expect(dialog.locator('[data-fingerprint]')).toHaveText(pairs(newFingerprint))
  await expect(dialog.getByLabel(CONFIRM)).not.toBeChecked()
  await expect(dialog.getByRole('button', { name: 'Next' })).toBeDisabled()
  expect(await authenticatedRequests(instance)).toBe(0)
  expect(await page.content()).not.toContain(instance.api_key)
  // the key pasted for the old certificate is gone: it is pasted again for the new one
  await dialog.getByLabel(CONFIRM).check()
  await dialog.getByRole('button', { name: 'Next' }).click()
  await expect(dialog.getByLabel('API key')).toHaveValue('')
  await context.close()
})

test('the key never appears in the page after the add', async ({ browser }, testInfo) => {
  const account = await enrolledOperator(testInfo.project.use.baseURL)
  const instance = fake(4)
  const { context, page } = await adminPage(browser, account)
  const dialog = await toKey(page, instance, { name: 'Key check' })
  await submitKey(dialog, instance, account)
  await expect(page.getByText('Key check was added. Its first poll is under way.')).toBeVisible()
  const look = async () => {
    for (const frame of page.frames()) expect(await frame.content()).not.toContain(instance.api_key)
    expect(page.url()).not.toContain(instance.api_key)
    const stored = await page.evaluate(async () => ({
      local: JSON.stringify({ ...localStorage }),
      session: JSON.stringify({ ...sessionStorage }),
      databases: JSON.stringify(indexedDB.databases ? await indexedDB.databases() : []),
      values: [...document.querySelectorAll('input, textarea')].map((x) => x.value).join('\n'),
      history: JSON.stringify(history.state),
      resources: performance.getEntriesByType('resource').map((r) => r.name).join('\n'),
    }))
    for (const [where, text] of Object.entries(stored)) expect(text, where).not.toContain(instance.api_key)
    const cookies = JSON.stringify(await context.cookies())
    expect(cookies).not.toContain(instance.api_key)
  }
  await look()
  await dialog.getByRole('button', { name: 'Close the window' }).click()
  await expect(page.locator('[data-instance="Key check"]')).toBeVisible()
  await look()
  // nor in what the console answers about it: its page and the edit box
  await openInstance(page, 'Key check')
  await look()
  await moreAction(page, 'Key check', 'Edit')
  await expect(page.getByRole('dialog', { name: 'Edit Key check' })).toBeVisible()
  await look()
  await context.close()
})

test('certificate change is reviewed and polling resumes', async ({ browser }, testInfo) => {
  const baseURL = testInfo.project.use.baseURL
  const account = await enrolledOperator(baseURL)
  const instance = fake(5)
  await addByApi(baseURL, account, instance, { name: 'Renewed' })
  const [, newPin] = await control(`new-cert ${instance.name}`)
  const { context, page } = await adminPage(browser, account)
  await openInstance(page, 'Renewed')
  const replace = page.locator('[data-card="link"]').getByRole('button', { name: 'Replace the key' })

  // the key does not leave towards a key that was not confirmed
  const before = await authenticatedRequests(instance)
  await replace.click()
  let box = page.getByRole('dialog', { name: 'Paste the key of Renewed' })
  await box.getByLabel('API key').fill(instance.api_key)
  await box.getByLabel('Verification code').fill(account.backupCodes.shift())
  await box.getByRole('button', { name: 'Save' }).click()
  await expect(box.getByText(/^The instance presents a different key from the one confirmed\./)).toBeVisible()
  expect(await authenticatedRequests(instance)).toBe(before)

  await box.getByRole('button', { name: 'Review the certificate' }).click()
  box = page.getByRole('dialog', { name: 'Review the certificate of Renewed' })
  await expect(box.locator('[data-pin="confirmed"]')).toHaveText(pairs(instance.spki_sha256))
  await expect(box.locator('[data-pin="presented"]')).toHaveText(pairs(newPin))
  await expect(box.getByRole('button', { name: 'Trust the new key' })).toBeDisabled()
  await box.getByLabel(CONFIRM).check()
  await box.getByLabel('Verification code').fill(account.backupCodes.shift())
  await box.getByRole('button', { name: 'Trust the new key' }).click()
  await expect(page.getByText('The new key of Renewed is trusted.')).toBeVisible()

  // authenticated reads go through again, on the new key (the collector's poll takes the same path)
  await replace.click()
  box = page.getByRole('dialog', { name: 'Paste the key of Renewed' })
  await box.getByLabel('API key').fill(instance.api_key)
  await box.getByLabel('Verification code').fill(account.backupCodes.shift())
  await box.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('The key of Renewed was saved.')).toBeVisible()
  expect(await authenticatedRequests(instance)).toBeGreaterThan(before)
  await context.close()
})

test('removal asks for the name and a code', async ({ browser }, testInfo) => {
  const baseURL = testInfo.project.use.baseURL
  const account = await enrolledOperator(baseURL)
  const instance = fake(6)
  await addByApi(baseURL, account, instance, { name: 'To remove' })
  const { context, page } = await adminPage(browser, account)
  await openInstance(page, 'To remove')
  await moreAction(page, 'To remove', 'Remove from the console')
  const box = page.getByRole('dialog', { name: 'Remove To remove?' })
  const remove = box.getByRole('button', { name: 'Remove', exact: true })
  await expect(remove).toBeDisabled()
  await box.getByLabel('Type the name of the instance to confirm').fill('to remove')
  await box.getByLabel('Verification code').fill('000000')
  await expect(remove).toBeDisabled()
  await box.getByLabel('Type the name of the instance to confirm').fill('To remove')
  await expect(remove).toBeEnabled()
  // a wrong code removes nothing
  await remove.click()
  await expect(box.getByText('Incorrect code. Nothing was changed.')).toBeVisible()
  await box.getByLabel('Verification code').fill(account.backupCodes.shift())
  await remove.click()
  await expect(page.getByText('To remove was removed and its key revoked.')).toBeVisible()
  await expect(page).toHaveURL(/\/instances$/)
  await expect(page.locator('[data-instance="To remove"]')).toHaveCount(0)
  await context.close()
})

/** A fleet_operator made by an administrator through the API, past its first access. */
async function fleetOperator(baseURL, admin) {
  const api = await apiContext(baseURL)
  const username = `op-${Date.now().toString(36)}-${randomBytes(3).toString('hex')}`
  let account
  try {
    let { csrf } = await passwordStep(api, admin)
    ;({ csrf } = await call(api, 'POST', '/auth/second-factor', { data: { code: admin.backupCodes.shift() }, csrf }))
    const { data } = await call(api, 'POST', '/operators', { data: { username, display_name: 'Lee Operator', role: 'fleet_operator' }, csrf, code: admin.backupCodes.shift() })
    account = { username, password: data.temporary_password }
  } finally {
    await api.dispose()
  }
  const own = await apiContext(baseURL)
  try {
    let { csrf } = await passwordStep(own, account)
    ;({ csrf } = await call(own, 'POST', '/auth/enroll/password', { data: { new_password: PASSWORD }, csrf }))
    account.password = PASSWORD
    const { data: secret, csrf: c2 } = await call(own, 'POST', '/auth/enroll/totp', { csrf })
    account.secret = secret.secret
    const { data } = await call(own, 'POST', '/auth/enroll/totp/confirm', { data: { code: await nextCode(account) }, csrf: c2 })
    account.backupCodes = data.backup_codes
  } finally {
    await own.dispose()
  }
  return account
}

test('an operator has no add entry', async ({ browser }, testInfo) => {
  const baseURL = testInfo.project.use.baseURL
  const admin = await enrolledOperator(baseURL)
  const operator = await fleetOperator(baseURL, admin)
  const { context, page } = await freshContext(browser)
  await collectorNotStarted(context)
  await signIn(page, operator, { backup: true })
  await expect(page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  await page.goto('/instances')
  await expect(page.getByRole('heading', { level: 1, name: 'Instances' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Add an instance' })).toHaveCount(0)
  await page.goto('/instances/add')
  await expect(page.getByRole('heading', { level: 1, name: 'Page not found' })).toBeVisible()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  // and the server refuses the routes themselves
  const api = await apiContext(baseURL)
  try {
    let { csrf } = await passwordStep(api, operator)
    ;({ csrf } = await call(api, 'POST', '/auth/second-factor', { data: { code: operator.backupCodes.shift() }, csrf }))
    const res = await api.fetch('/api/v1/instances/probe', { method: 'POST', data: { url: fake(1).url }, headers: { 'X-CSRF-Token': csrf } })
    expect(res.status()).toBe(403)
  } finally {
    await api.dispose()
  }
  await context.close()
})

test('loopback address is refused', async ({ browser }, testInfo) => {
  const account = await enrolledOperator(testInfo.project.use.baseURL)
  const instance = fake(1)
  const { context, page } = await adminPage(browser, account)
  await page.goto('/instances/add')
  const dialog = page.getByRole('dialog', { name: 'Add an instance' })
  // the fake instance itself, by its loopback address: the seam is on, the guard stays whole
  await dialog.getByLabel('Address').fill(`https://127.0.0.1:${instance.port}`)
  await dialog.getByRole('button', { name: 'Connect' }).click()
  await expect(dialog.getByRole('alert')).toHaveText('This address is refused: loopback, link-local and cloud metadata addresses are not allowed.')
  await expect(dialog.getByRole('button', { name: 'Connect' })).toBeDisabled()
  await expect(dialog.getByText('Step 1 of 3')).toBeVisible()
  await context.close()
})
