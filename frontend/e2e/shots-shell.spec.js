import path from 'node:path'
import { expect, test } from '@playwright/test'
import { staticApi } from './support/static.js'
import { contextFor, GRID, shootGrid, shotDir, shotName, watchErrors } from './support/shots.js'

// The shell on the Overview page, in the six combinations of the grid (static mode: API intercepted). Files take
// the prefix `shell-`: shots-overview.spec.js writes the overview-*.png of the zone itself.
test('shell on the overview', async ({ browser }, testInfo) => {
  const files = await shootGrid(browser, testInfo, {
    screen: 'shell-overview',
    url: '/overview',
    prepare: (context) => staticApi(context),
    ready: (page) => expect(page.getByRole('heading', { level: 1 })).toBeVisible(),
  })
  expect(files.map((f) => path.basename(f))).toEqual(GRID.map((c) => shotName('shell-overview', c)))
})

// The open scope selector and account menu, beside the mockup's rail and top bar
test('shell with its menus open', async ({ browser }, testInfo) => {
  for (const c of [{ theme: 'atelier', mode: 'dark', lang: 'en', phone: false }, { theme: 'aurore', mode: 'light', lang: 'en', phone: false }]) {
    const context = await contextFor(browser, c)
    await staticApi(context)
    const page = await context.newPage()
    const errors = watchErrors(page)
    await page.goto('/overview')
    // the page drawn first: the menus open over the overview, not over its loading line
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await page.getByRole('button', { name: /Scope/ }).click()
    await page.screenshot({ path: path.join(shotDir(testInfo), `shell-overview-${c.theme}-${c.mode}-${c.lang}-scope-open.png`) })
    await page.keyboard.press('Escape')
    await page.getByRole('button', { name: /^Account:/ }).click()
    await page.screenshot({ path: path.join(shotDir(testInfo), `shell-overview-${c.theme}-${c.mode}-${c.lang}-account-open.png`) })
    expect(errors).toEqual([])
    await context.close()
  }
})

// The scope selector of an operator limited to two labels: its whole scope heads the list and is chosen
test('shell scope of an operator of two labels', async ({ browser }, testInfo) => {
  const files = await shootGrid(browser, testInfo, {
    screen: 'shell-scope-two-labels',
    url: '/overview',
    fullPage: false,
    prepare: (context) => staticApi(context, { role: 'fleet_viewer', wholeFleet: false, labels: ['client:a', 'client:b'] }),
    ready: async (page, c) => {
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
      if (c.phone) await page.getByRole('button', { name: 'Menu' }).click()
      const scope = page.getByRole('button', { name: /Scope|Périmètre/ })
      await expect(scope).toContainText(c.lang === 'fr' ? 'Tout mon périmètre' : 'My whole scope')
      await expect(scope.locator('.cnt')).toHaveText('3')
      await scope.click()
      await expect(page.locator('.scope-menu button')).toHaveCount(3)
    },
  })
  expect(files.map((f) => path.basename(f))).toEqual(GRID.map((c) => shotName('shell-scope-two-labels', c)))
})
