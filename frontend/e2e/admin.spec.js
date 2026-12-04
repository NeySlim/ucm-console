import { expect, test } from '@playwright/test'
import { collectorNotStarted, enrolledOperator, freshContext, signIn } from './support/real.js'
import { PHONE } from './support/shots.js'
import { adminApi, confirmStepUp, createByApi, enrol, inspect, seedInstances, unique } from './support/admin.js'

// The real console (scripts/ci/e2e.sh): Administration, every change confirmed by a fresh code (here a
// backup code of the administrator, so no test waits for the next TOTP step).

async function adminPage(browser, admin) {
  const session = await freshContext(browser)
  await collectorNotStarted(session.context)
  await signIn(session.page, admin, { backup: true })
  await expect(session.page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  await session.page.goto('/admin/operators')
  await expect(session.page.getByRole('heading', { level: 2, name: 'Operators' })).toBeVisible()
  return session
}

test('admin creates an operator scoped to a label, who then signs in and sees only that label', async ({ browser }, testInfo) => {
  const baseURL = testInfo.project.use.baseURL
  const admin = await enrolledOperator(baseURL)
  const [kept, other] = [unique('env:kept'), unique('env:other')]
  const ids = seedInstances([
    { name: unique('Kept'), url: `https://${unique('kept')}.instance.test`, labels: [kept] },
    { name: unique('Other'), url: `https://${unique('other')}.instance.test`, labels: [other] },
  ])
  const { context, page } = await adminPage(browser, admin)

  const username = unique('scoped')
  await page.getByRole('button', { name: 'Create an operator' }).click()
  const dialog = page.getByRole('dialog', { name: 'Create an operator' })
  await dialog.getByLabel(/^Username/).fill(username)
  await dialog.getByRole('radio', { name: 'Instances with these labels' }).check()
  await dialog.getByLabel(kept, { exact: true }).check()
  await confirmStepUp(page, 'Create an operator', admin.backupCodes.shift())
  const shown = page.getByRole('dialog', { name: 'Temporary password' })
  const temporary = (await shown.getByTestId('temporary-password').textContent()).trim()
  expect(temporary.length).toBeGreaterThanOrEqual(20)
  await shown.getByRole('button', { name: 'Close' }).last().click()
  await expect(page.getByText(temporary)).toHaveCount(0)
  const row = page.getByRole('row').filter({ hasText: username })
  await expect(row).toContainText(kept)
  await expect(row).toContainText('Fleet viewer')
  await expect(row).toContainText('Pending')

  // the new operator: own password and second factor, then a sign-in through the interface
  const operator = await enrol(baseURL, { username, password: temporary })
  const theirs = await freshContext(browser)
  await collectorNotStarted(theirs.context)
  await signIn(theirs.page, operator, { backup: true })
  await expect(theirs.page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  await expect(theirs.page.locator('a[href="/admin"], a[href="/audit"]')).toHaveCount(0)
  const labels = await (await theirs.page.request.get('/api/v1/labels')).json()
  expect(labels.data.labels.map((l) => l.name)).toEqual([kept])
  const instances = await (await theirs.page.request.get('/api/v1/instances')).json()
  expect(instances.data.instances.map((i) => i.id)).toEqual([Object.values(ids)[0]])
  await theirs.context.close()
  await context.close()
})

test('resetting a second factor forces a new enrolment', async ({ browser }, testInfo) => {
  const baseURL = testInfo.project.use.baseURL
  const admin = await enrolledOperator(baseURL)
  const target = await enrolledOperator(baseURL)
  const { context, page } = await adminPage(browser, admin)
  const panel = await inspect(page, target.username)
  await expect(panel).toContainText('Set up')
  await panel.getByRole('button', { name: 'Reset the second factor' }).click()
  await confirmStepUp(page, 'Reset the second factor', admin.backupCodes.shift())
  await expect(page.getByRole('row').filter({ hasText: target.username })).toContainText('Pending')

  const theirs = await freshContext(browser)
  await theirs.page.goto('/sign-in')
  await theirs.page.getByLabel('Username').fill(target.username)
  await theirs.page.getByLabel('Password', { exact: true }).fill(target.password)
  await theirs.page.getByRole('button', { name: 'Sign in' }).click()
  await expect(theirs.page.getByRole('heading', { level: 1, name: 'Set up your second factor' })).toBeVisible()
  await theirs.context.close()
  await context.close()
})

test('closing sessions signs the operator out', async ({ browser }, testInfo) => {
  const baseURL = testInfo.project.use.baseURL
  const admin = await enrolledOperator(baseURL)
  const target = await enrolledOperator(baseURL)
  const theirs = await freshContext(browser)
  await collectorNotStarted(theirs.context)
  await signIn(theirs.page, target, { backup: true })
  await expect(theirs.page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()

  const { context, page } = await adminPage(browser, admin)
  const panel = await inspect(page, target.username)
  await panel.getByRole('button', { name: 'Close all sessions' }).click()
  await confirmStepUp(page, 'Close all sessions', admin.backupCodes.shift())

  await theirs.page.goto('/account')
  await expect(theirs.page).toHaveURL(/\/sign-in\?next=%2Faccount/)
  await expect(theirs.page.getByRole('heading', { level: 1, name: 'Sign in' })).toBeVisible()
  await theirs.context.close()
  await context.close()
})

test('an operator typing the admin URL gets not found', async ({ browser }, testInfo) => {
  const baseURL = testInfo.project.use.baseURL
  const admin = await enrolledOperator(baseURL)
  const session = await adminApi(baseURL, admin)
  const created = await createByApi(session, admin, { role: 'fleet_operator' })
  await session.api.dispose()
  const operator = await enrol(baseURL, created)
  const { context, page } = await freshContext(browser)
  await collectorNotStarted(context)
  await signIn(page, operator, { backup: true })
  await expect(page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  await expect(page.locator('a[href="/admin"], a[href="/audit"]')).toHaveCount(0)
  for (const url of ['/admin', '/admin/operators', '/admin/settings', '/audit']) {
    await page.goto(url)
    await expect(page.getByRole('heading', { level: 1, name: 'Page not found' }), url).toBeVisible()
  }
  // the server refuses as well: the page is not the only guard
  expect((await page.request.get('/api/v1/operators')).status()).toBe(403)
  await context.close()
})

test('the roles matrix fits a phone: every role of every action is on screen', async ({ browser }, testInfo) => {
  const admin = await enrolledOperator(testInfo.project.use.baseURL)
  const { context, page } = await freshContext(browser, PHONE)
  await collectorNotStarted(context)
  await signIn(page, admin, { backup: true })
  await expect(page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  await page.goto('/admin/roles')
  const cells = page.locator('.role-matrix tbody td')
  await expect(cells).toHaveCount(24)
  const width = page.viewportSize().width
  const outside = await cells.evaluateAll((tds, w) => tds.filter((td) => {
    const r = td.getBoundingClientRect()
    return r.left < 0 || r.right > w
  }).length, width)
  expect(outside).toBe(0)
  // each answer says whose it is: the role is written beside it once the columns are gone
  await expect(page.locator('.role-matrix tbody tr').first()).toContainText('Fleet viewer', { useInnerText: true })
  // each action's name is whole, in French where they are longest: it wraps instead of running past the card
  await page.evaluate(() => localStorage.setItem('ucm-console-language', 'fr'))
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('lang', 'fr')
  await expect(cells).toHaveCount(24)
  const cut = await page.locator('.role-matrix tbody th').evaluateAll((ths) => ths.filter((th) => th.scrollWidth > th.clientWidth || th.getBoundingClientRect().right > th.closest('.scroll').getBoundingClientRect().right + 0.5).length)
  expect(cut).toBe(0)
  await context.close()
})

test('with the inspector open at 1440, the operators table fits without scrolling', async ({ browser }, testInfo) => {
  const admin = await enrolledOperator(testInfo.project.use.baseURL)
  const { context, page } = await adminPage(browser, admin)
  await inspect(page, admin.username)
  const table = page.locator('.admin-split.open table.tbl')
  await expect(table).toBeVisible()
  const [wide, room] = await table.evaluate((t) => [t.scrollWidth, t.parentElement.clientWidth])
  expect(wide).toBeLessThanOrEqual(room)
  // the last column is within the page's width beside the inspector (other tests add rows: no vertical check)
  const last = await table.getByRole('columnheader', { name: 'Last sign-in' }).evaluate((h) => h.getBoundingClientRect().right <= window.innerWidth)
  expect(last).toBe(true)
  await context.close()
})
