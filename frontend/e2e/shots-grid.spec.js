import { createHash } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, test } from '@playwright/test'
import { GRID, shootGrid, shotName } from './support/shots.js'
import { account } from './support/fleet.js'
import { freshAddress, signedInState } from './support/real.js'

// The common grid on the Instances screen, against the simulated fleet: the six files with the mockup's names,
// and two runs that give the same files (the date zone is painted over).

const sha = (file) => createHash('sha256').update(readFileSync(file)).digest('hex')

async function grid(browser, testInfo, baseURL) {
  const state = await signedInState(baseURL, account('fleet_viewer'))
  return shootGrid(browser, testInfo, {
    screen: 'instances',
    url: '/instances',
    prepare: async (context) => {
      await context.addCookies(state.cookies)
      await context.setExtraHTTPHeaders({ 'X-Forwarded-For': freshAddress() })
    },
    ready: (page) => expect(page.locator('li[data-instance]')).toHaveCount(12),
    // the date zone: the top bar (freshness of the collector) and the foot of the rail (its last round)
    mask: (page) => [page.locator('header.top'), page.locator('.rail-foot')],
  })
}

test('the grid produces six files per screen with the mockup names', async ({ browser, baseURL }, testInfo) => {
  const files = await grid(browser, testInfo, baseURL)
  expect(files.map((f) => path.basename(f))).toEqual(GRID.map((c) => shotName('instances', c)))
  expect(files.map((f) => path.basename(f))).toEqual([
    'instances-atelier-dark-en.png',
    'instances-atelier-light-fr.png',
    'instances-aurore-dark-fr.png',
    'instances-aurore-light-en.png',
    'instances-atelier-light-en-390.png',
    'instances-aurore-dark-fr-390.png',
  ])
  for (const f of files) expect(existsSync(f), f).toBe(true)
})

test('two runs give identical files', async ({ browser, baseURL }, testInfo) => {
  const first = (await grid(browser, testInfo, baseURL)).map(sha)
  const second = (await grid(browser, testInfo, baseURL)).map(sha)
  expect(second).toEqual(first)
})
