import { expect, test } from '@playwright/test'
import { GRID, shootGrid } from './support/shots.js'
import { enrolledOperator, signedInState } from './support/real.js'
import { adminApi, createByApi, seedInstances, settled, sharedSession, shootSome, unique } from './support/admin.js'

// The screens of the admin zone on the real console: the home page in the six combinations of the grid,
// each section in Atelier dark (en) and Atelier light (fr). Screens are found by structure, not by words.
const SECTIONS = GRID.slice(0, 2)
test.describe.configure({ mode: 'serial' })

let prepare

test('administration', async ({ browser }, testInfo) => {
  test.setTimeout(240000)
  const baseURL = testInfo.project.use.baseURL
  const admin = await enrolledOperator(baseURL)
  seedInstances(
    [['env:production', 'site:paris'], ['env:production', 'client:a'], ['env:staging'], ['env:lab'], ['env:lab', 'fips']].map((labels, i) => ({
      name: `Instance ${i + 1}`,
      url: `https://${unique('shot')}.instance.test`,
      labels,
    })),
  )
  const session = await adminApi(baseURL, admin)
  await createByApi(session, admin, { username: unique('sortega'), displayName: 'Sam Ortega', role: 'fleet_operator', scope: { kind: 'labels', values: ['env:production'] } })
  await createByApi(session, admin, { username: unique('lpark'), displayName: 'Lee Park', role: 'fleet_operator', scope: { kind: 'labels', values: ['env:lab', 'env:staging'] } })
  await createByApi(session, admin, { username: unique('alaine'), displayName: 'Ari Laine', role: 'fleet_viewer', scope: { kind: 'all', values: [] } })
  await session.api.dispose()
  prepare = sharedSession(await signedInState(baseURL, admin))

  const home = await shootGrid(browser, testInfo, { screen: 'admin', url: '/admin', prepare, ready: settled((page, c, timeout) => expect(page.locator('.admin-tiles .rcard')).toHaveCount(5, { timeout })) })
  expect(home).toHaveLength(6)
})

test('sections', async ({ browser }, testInfo) => {
  test.setTimeout(240000)
  const rows = settled((page, c, timeout) => expect(page.locator('.tbl tbody tr').first()).toBeVisible({ timeout }))
  const shots = [
    await shootSome(browser, testInfo, SECTIONS, { screen: 'admin-operators', url: '/admin/operators', prepare, ready: rows }),
    await shootSome(browser, testInfo, SECTIONS, {
      screen: 'admin-operators-inspector',
      url: '/admin/operators',
      prepare,
      ready: async (page) => {
        await rows(page)
        await page.locator('.tbl tbody tr').nth(1).locator('button.linkish').click()
        await expect(page.locator('.inspector')).toBeVisible()
      },
    }),
    await shootSome(browser, testInfo, SECTIONS, {
      screen: 'admin-operators-create',
      url: '/admin/operators',
      prepare,
      ready: async (page) => {
        await rows(page)
        await page.locator('.head .btn.pri').click()
        await expect(page.locator('.dlg .radio-card')).toHaveCount(3)
      },
    }),
    await shootSome(browser, testInfo, SECTIONS, { screen: 'admin-roles', url: '/admin/roles', prepare, ready: settled((page, c, timeout) => expect(page.locator('.role-matrix tbody tr')).toHaveCount(8, { timeout })) }),
    await shootSome(browser, testInfo, SECTIONS, { screen: 'admin-labels', url: '/admin/labels', prepare, ready: rows }),
    await shootSome(browser, testInfo, SECTIONS, { screen: 'admin-settings', url: '/admin/settings', prepare, ready: settled((page, c, timeout) => expect(page.locator('.settings-savebar')).toBeVisible({ timeout })) }),
  ]
  expect(shots.flat()).toHaveLength(12)
})
