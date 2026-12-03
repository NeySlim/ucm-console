import { expect, test } from '@playwright/test'
import { PASSWORD, collectorNotStarted, createOperator, enrolledOperator, freshContext, nextCode, signIn, signOut, totpAt, stepNow } from './support/real.js'

// The real console (scripts/ci/e2e.sh): sign-in, second factor, first access, sign-out.

test('first sign-in forces enrolment then lands on the overview', async ({ browser }) => {
  const { context, page } = await freshContext(browser)
  await collectorNotStarted(context)
  const admin = { username: process.env.CONSOLE_E2E_ADMIN_USERNAME, password: process.env.CONSOLE_E2E_ADMIN_PASSWORD }
  await page.goto('/overview')
  await expect(page).toHaveURL('/sign-in?next=%2Foverview')
  await page.getByLabel('Username').fill(admin.username)
  await page.getByLabel('Password', { exact: true }).fill(admin.password)
  await page.getByRole('button', { name: 'Sign in' }).click()

  // nothing else opens before the enrolment: every page comes back to it
  await expect(page.getByRole('heading', { level: 1, name: 'Choose your password' })).toBeVisible()
  await page.goto('/admin')
  await expect(page.getByRole('heading', { level: 1, name: 'Choose your password' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toHaveCount(0)
  await page.getByLabel('New password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Confirm' }).click()

  await expect(page.getByRole('heading', { level: 1, name: 'Set up your second factor' })).toBeVisible()
  await expect(page.locator('code.secret')).toHaveAttribute('data-secret', /^[A-Z2-7]{16,}$/)
  const drawn = await page.locator('code.secret').getAttribute('data-secret')
  await page.goto('/overview')
  await expect(page.getByRole('heading', { level: 1, name: 'Set up your second factor' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toHaveCount(0)
  await expect(page.getByRole('img', { name: 'QR code of the authenticator key' })).toBeVisible()
  await expect(page.locator('code.secret')).toHaveAttribute('data-secret', /^[A-Z2-7]{16,}$/)
  const secret = await page.locator('code.secret').getAttribute('data-secret')
  // the key is never kept by the browser: a new page draws a new one
  expect(secret).not.toBe(drawn)
  await page.getByLabel('Verification code').fill(totpAt(secret, stepNow()))
  await page.getByRole('button', { name: 'Confirm' }).click()

  await expect(page.getByRole('heading', { level: 1, name: 'Backup codes' })).toBeVisible()
  await expect(page.locator('.codes-list li')).toHaveCount(10)
  const go = page.getByRole('button', { name: 'Continue to the console' })
  await expect(go).toBeDisabled()
  await page.getByLabel('I have saved my backup codes').check()
  await go.click()
  await expect(page).toHaveURL('/overview')
  await expect(page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  // nothing of the first access is kept in the browser
  const stored = await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }]))
  expect(stored).not.toContain(secret)
  await context.close()
})

test('wrong password and unknown account read the same', async ({ browser }) => {
  const known = createOperator()
  const { context, page } = await freshContext(browser)
  await page.goto('/sign-in')
  const attempt = async (username) => {
    await page.getByLabel('Username').fill(username)
    await page.getByLabel('Password', { exact: true }).fill('not the password at all')
    const [res] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith('/api/v1/auth/login')),
      page.getByRole('button', { name: 'Sign in' }).click(),
    ])
    const shown = page.getByRole('alert')
    await expect(shown).toBeVisible()
    return { status: res.status(), body: await res.json(), shown: await shown.textContent() }
  }
  const wrong = await attempt(known.username)
  const unknown = await attempt(`nobody-${known.username}`)
  expect(wrong.shown).toBe('Incorrect username or password.')
  expect(unknown).toEqual(wrong)
  await context.close()
})

test('a spent TOTP code is refused', async ({ browser }, testInfo) => {
  const account = await enrolledOperator(testInfo.project.use.baseURL)
  const { context, page } = await freshContext(browser)
  await collectorNotStarted(context)
  await page.goto('/sign-in')
  await page.getByLabel('Username').fill(account.username)
  await page.getByLabel('Password', { exact: true }).fill(account.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  const code = await nextCode(account)
  await page.getByLabel('Verification code').fill(code)
  await expect(page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  await signOut(page)

  await page.getByLabel('Username').fill(account.username)
  await page.getByLabel('Password', { exact: true }).fill(account.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByLabel('Verification code').fill(code)
  await expect(page.getByText('Incorrect code. A code can be used only once.')).toBeVisible()
  await expect(page.getByRole('heading', { level: 1, name: 'Second factor' })).toBeVisible()
  await context.close()
})

test('a backup code signs in once', async ({ browser }, testInfo) => {
  const account = await enrolledOperator(testInfo.project.use.baseURL)
  const { context, page } = await freshContext(browser)
  await collectorNotStarted(context)
  const code = account.backupCodes[0]
  await signIn(page, account, { backup: true })
  await expect(page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  await expect(page.getByText('9 backup codes left after this one.')).toBeVisible()
  await signOut(page)

  await page.getByLabel('Username').fill(account.username)
  await page.getByLabel('Password', { exact: true }).fill(account.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('button', { name: 'Use a backup code' }).click()
  await page.getByLabel('Backup code').fill(code)
  await page.getByRole('button', { name: 'Verify' }).click()
  await expect(page.getByText('Incorrect code. A code can be used only once.')).toBeVisible()
  await expect(page.getByRole('heading', { level: 1, name: 'Second factor' })).toBeVisible()
  await context.close()
})

test('sign out returns to sign-in and the back button shows nothing', async ({ browser }, testInfo) => {
  const account = await enrolledOperator(testInfo.project.use.baseURL)
  const { context, page } = await freshContext(browser)
  await collectorNotStarted(context)
  await signIn(page, account)
  await expect(page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  await page.getByRole('button', { name: /^Account:/ }).click()
  await page.getByRole('link', { name: 'My account' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'My account' })).toBeVisible()
  await signOut(page)
  await expect(page.getByText('You are signed out.')).toBeVisible()

  await page.goBack()
  await expect(page).toHaveURL(/\/sign-in\?next=/)
  await expect(page.getByRole('heading', { level: 1, name: 'Sign in' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toHaveCount(0)
  await expect(page.getByRole('heading', { level: 1, name: 'My account' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: /^Account:/ })).toHaveCount(0)
  await context.close()
})
