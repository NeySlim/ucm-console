import { expect, test } from '@playwright/test'
import { GRID, shootGrid } from './support/shots.js'
import { enrolledOperator, signedInState } from './support/real.js'
import { adminApi, createByApi, settled, sharedSession, shootSome, unique } from './support/admin.js'

// The audit log on the real console: the journal in the six combinations of the grid, one entry's detail
// in Atelier dark (en) and Atelier light (fr).

test('audit log', async ({ browser }, testInfo) => {
  test.setTimeout(240000)
  const baseURL = testInfo.project.use.baseURL
  const admin = await enrolledOperator(baseURL)
  const session = await adminApi(baseURL, admin)
  await createByApi(session, admin, { username: unique('sortega'), displayName: 'Sam Ortega', role: 'fleet_operator' })
  await session.api.dispose()
  const prepare = sharedSession(await signedInState(baseURL, admin))
  const rows = settled((page, c, timeout) => expect(page.locator('.tbl tbody tr').first()).toBeVisible({ timeout }))

  const journal = await shootGrid(browser, testInfo, { screen: 'audit', url: '/audit', prepare, ready: rows })
  const detail = await shootSome(browser, testInfo, GRID.slice(0, 2), {
    screen: 'audit-detail',
    url: '/audit',
    prepare,
    ready: async (page) => {
      await rows(page)
      await page.locator('.tbl tbody tr').first().locator('button.linkish').click()
      await expect(page.locator('.dlg .audit-detail')).toBeVisible()
    },
  })
  expect([...journal, ...detail]).toHaveLength(8)
})
