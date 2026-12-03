import path from 'node:path'
import { expect, test } from '@playwright/test'
import { staticApi } from './support/static.js'
import { contextFor, shootGrid, shotDir, watchErrors } from './support/shots.js'

// The shell on the empty Overview page, in the six combinations of the grid (static mode: API intercepted)
test('shell on the overview', async ({ browser }, testInfo) => {
  const files = await shootGrid(browser, testInfo, {
    screen: 'overview',
    url: '/overview',
    prepare: (context) => staticApi(context),
    ready: (page) => expect(page.getByRole('heading', { level: 1 })).toBeVisible(),
  })
  expect(files).toHaveLength(6)
})

// The open scope selector and account menu, beside the mockup's rail and top bar
test('shell with its menus open', async ({ browser }, testInfo) => {
  for (const c of [{ theme: 'atelier', mode: 'dark', lang: 'en', phone: false }, { theme: 'aurore', mode: 'light', lang: 'en', phone: false }]) {
    const context = await contextFor(browser, c)
    await staticApi(context)
    const page = await context.newPage()
    const errors = watchErrors(page)
    await page.goto('/overview')
    await page.getByRole('button', { name: /Scope/ }).click()
    await page.screenshot({ path: path.join(shotDir(testInfo), `overview-${c.theme}-${c.mode}-${c.lang}-scope-open.png`) })
    await page.keyboard.press('Escape')
    await page.getByRole('button', { name: /^Account:/ }).click()
    await page.screenshot({ path: path.join(shotDir(testInfo), `overview-${c.theme}-${c.mode}-${c.lang}-account-open.png`) })
    expect(errors).toEqual([])
    await context.close()
  }
})
