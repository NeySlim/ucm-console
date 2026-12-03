import { expect, test } from '@playwright/test'
import { collectorNotStarted, enrolledOperator, freshContext, signIn } from './support/real.js'

// The real console (scripts/ci/e2e.sh): my account, each change confirmed by a fresh code.

test('password change closes the other session', async ({ browser }, testInfo) => {
  const account = await enrolledOperator(testInfo.project.use.baseURL)
  const here = await freshContext(browser)
  const there = await freshContext(browser)
  await collectorNotStarted(here.context)
  await collectorNotStarted(there.context)
  await signIn(here.page, account)
  await expect(here.page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  await signIn(there.page, account, { backup: true })
  await expect(there.page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()

  await here.page.goto('/account')
  await expect(here.page.getByText(there.address)).toBeVisible()
  await here.page.getByLabel('Current password').fill(account.password)
  await here.page.getByLabel('New password').fill('another passphrase for this account')
  await here.page.getByRole('button', { name: 'Change the password' }).click()
  const dialog = here.page.getByRole('dialog', { name: 'Confirm with your second factor' })
  await dialog.getByLabel('Verification code').fill(account.backupCodes.shift())
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  await expect(here.page.getByText('Your other sessions were closed.')).toBeVisible()
  await expect(dialog).toHaveCount(0)
  await expect(here.page.getByText(there.address)).toHaveCount(0)
  await expect(here.page.getByText('This session')).toBeVisible()

  await there.page.goto('/overview')
  await expect(there.page).toHaveURL(/\/sign-in\?next=%2Foverview/)
  await expect(there.page.getByRole('heading', { level: 1, name: 'Sign in' })).toBeVisible()
  // this session goes on with its new id
  await here.page.reload()
  await expect(here.page.getByRole('heading', { level: 1, name: 'My account' })).toBeVisible()
  await here.context.close()
  await there.context.close()
})

test('new backup codes need a fresh code', async ({ browser }, testInfo) => {
  const account = await enrolledOperator(testInfo.project.use.baseURL)
  const { context, page } = await freshContext(browser)
  await collectorNotStarted(context)
  await signIn(page, account, { backup: true })
  await expect(page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  await page.goto('/account')
  await expect(page.getByText('9 backup codes left')).toBeVisible()

  await page.getByRole('button', { name: 'Generate new backup codes' }).click()
  const dialog = page.getByRole('dialog', { name: 'Confirm with your second factor' })
  await dialog.getByLabel('Verification code').fill('AAAA-AAAA-AAAA-AAAA')
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  await expect(dialog.getByText('Incorrect code. Nothing was changed.')).toBeVisible()
  await expect(page.getByText('9 backup codes left')).toBeVisible()
  await expect(page.locator('.codes-list')).toHaveCount(0)

  const old = account.backupCodes.shift()
  await dialog.getByLabel('Verification code').fill(old)
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(page.locator('.codes-list li')).toHaveCount(10)
  await expect(page.getByText('10 backup codes left')).toBeVisible()
  const fresh = await page.locator('.codes-list li').allTextContents()
  expect(fresh).not.toContain(old)
  expect(fresh.some((c) => account.backupCodes.includes(c))).toBe(false)
  await context.close()
})
