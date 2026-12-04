import { expect, test } from '@playwright/test'
import { staticApi } from './support/static.js'
import { PHONE, noHorizontalOverflow, watchErrors } from './support/shots.js'

const RAIL = ['/overview', '/instances', '/expiry', '/backups', '/versions', '/alerts', '/reports', '/audit', '/admin']

test('keyboard reaches every rail entry', async ({ page }) => {
  await staticApi(page)
  await page.goto('/overview')
  await expect(page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused()
  const reached = []
  for (let i = 0; i < 30 && reached.length < RAIL.length; i += 1) {
    await page.keyboard.press('Tab')
    const href = await page.evaluate(() => (document.activeElement?.closest('nav') ? document.activeElement.getAttribute('href') : null))
    if (href) reached.push(href)
  }
  expect(reached).toEqual(RAIL)
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/admin$/)
  await expect(page.getByRole('link', { name: 'Administration' })).toHaveAttribute('aria-current', 'page')
  await expect(page).toHaveTitle('Administration · UCM Console')
})

test('phone width shows the menu and no horizontal scroll', async ({ browser }) => {
  const context = await browser.newContext(PHONE)
  await staticApi(context)
  const page = await context.newPage()
  await page.goto('/overview')
  await expect(page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  const menu = page.getByRole('button', { name: 'Menu' })
  const nav = page.getByRole('navigation', { name: 'Main navigation' })
  await expect(menu).toBeVisible()
  await expect(nav).toBeHidden()
  await noHorizontalOverflow(page, 'closed')
  await menu.click()
  await expect(menu).toHaveAttribute('aria-expanded', 'true')
  await expect(nav.getByRole('link', { name: 'Backups' })).toBeVisible()
  await noHorizontalOverflow(page, 'open')
  await nav.getByRole('link', { name: 'Backups' }).click()
  await expect(page).toHaveURL(/\/backups$/)
  await expect(nav).toBeHidden()
  await expect(page.getByRole('button', { name: /^Account:/ })).toBeVisible()
  await noHorizontalOverflow(page, 'backups')
  await context.close()
})

test('no console error on any route', async ({ page }) => {
  await staticApi(page)
  const errors = watchErrors(page)
  const pages = [
    ['/', 'Fleet posture'],
    ['/instances', 'Instances'],
    ['/instances/add', 'Instances'],
    ['/expiry', 'Expiry'],
    ['/backups', 'Backups'],
    ['/versions', 'Versions and drift'],
    ['/alerts', 'Alerts'],
    ['/reports', 'Reports'],
    ['/audit', 'Audit log'],
    ['/admin', 'Administration'],
    ['/account', 'My account'],
    // an active session does not stay on sign-in: it goes on to the console
    ['/sign-in', 'Fleet posture'],
    ['/trust', 'Page not found'],
  ]
  for (const [url, title] of pages) {
    await page.goto(url)
    await expect(page.getByRole('heading', { level: 1, name: title }), url).toBeVisible()
  }
  expect(errors).toEqual([])
})

test('a page of another role is not found and its entry is absent', async ({ page }) => {
  await staticApi(page, { role: 'fleet_operator', wholeFleet: false, labels: ['client:a', 'env:lab'] })
  await page.goto('/admin')
  await expect(page.getByRole('heading', { level: 1, name: 'Page not found' })).toBeVisible()
  await expect(page.locator('a[href="/admin"], a[href="/audit"]')).toHaveCount(0)
  // two labels: the operator's whole scope is chosen first
  await expect(page.getByRole('button', { name: /Scope/ })).toContainText('My whole scope')
})

test('theme, mode, language and scope survive a reload', async ({ page }) => {
  await staticApi(page)
  await page.goto('/overview')
  await page.getByRole('button', { name: /^Account:/ }).click()
  await page.getByRole('button', { name: 'Aurore' }).click()
  await page.getByRole('button', { name: 'Light' }).click()
  await page.getByRole('button', { name: 'Français' }).click()
  await page.getByRole('button', { name: /Périmètre/ }).click()
  await page.getByRole('button', { name: /client:a/ }).click()
  await page.reload()
  await expect(page.getByRole('heading', { level: 1, name: 'Posture du parc' })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'aurore')
  await expect(page.locator('html')).toHaveAttribute('data-mode', 'light')
  await expect(page.locator('html')).toHaveAttribute('lang', 'fr')
  await expect(page.getByRole('button', { name: /Périmètre/ })).toContainText('client:a')
  await expect(page.getByText('1 instance sur 2 répond')).toBeVisible()
})

test('a session that is not active goes to sign-in', async ({ page }) => {
  // sign-in resumes the step the session is at
  for (const [state, query, title] of [['anonymous', '', 'Sign in'], ['second_factor', '', 'Second factor'], ['expired', '&reason=expired', 'Sign in']]) {
    await staticApi(page, { state })
    await page.goto('/expiry')
    await expect(page).toHaveURL(`/sign-in?next=%2Fexpiry${query}`)
    await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible()
    await expect(page.getByRole('navigation', { name: 'Main navigation' })).toHaveCount(0)
    await page.unrouteAll()
  }
})

test('the shell opens without scope or collector', async ({ page }) => {
  await staticApi(page, { scope: false, collector: false })
  // Only the 404 of the absent collector is expected; any other console error fails the test.
  const errors = []
  page.on('console', (m) => m.type() === 'error' && !m.location().url.includes('/api/v1/collector') && errors.push(m.text()))
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto('/overview')
  await expect(page.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Account: Dana Martin, Console administrator' })).toBeVisible()
  await expect(page.getByRole('button', { name: /Scope/ })).toHaveCount(0)
  await expect(page.locator('.rail-foot')).toBeVisible()
  expect(errors).toEqual([])
})

test('the report sheet is written in the ink of the mockup, not pure black', async ({ page }) => {
  await staticApi(page)
  await page.goto('/reports')
  const sheet = page.locator('.doc').first()
  await expect(sheet).toBeVisible()
  expect(await sheet.evaluate((e) => getComputedStyle(e).color)).toBe('rgb(19, 37, 59)')
})

test('phone: the grouping control keeps its width beside the title, as the mockup', async ({ browser }) => {
  const context = await browser.newContext(PHONE)
  await staticApi(context)
  const page = await context.newPage()
  await page.goto('/instances')
  const seg = page.locator('.card > header .seg').first()
  await expect(seg).toBeVisible()
  const [segWidth, headWidth] = await seg.evaluate((s) => [s.getBoundingClientRect().width, s.closest('header').clientWidth])
  expect(segWidth).toBeLessThan(headWidth * 0.8)
  await context.close()
})

test('phone: the add wizard keeps its buttons in view while its content scrolls', async ({ browser }) => {
  const context = await browser.newContext({ ...PHONE, viewport: { width: 390, height: 420 } })
  await staticApi(context)
  const page = await context.newPage()
  await page.goto('/instances/add')
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  const scrolls = await dialog.evaluate((d) => d.scrollHeight > d.clientHeight)
  expect(scrolls).toBe(true)
  await expect(dialog.locator('footer')).toBeInViewport({ ratio: 1 })
  await context.close()
})
