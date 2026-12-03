import path from 'node:path'
import { expect, test } from '@playwright/test'
import { contextFor, GRID, noHorizontalOverflow, shootGrid, shotDir, shotName, watchErrors } from './support/shots.js'
import { collectorNotStarted, enrolledOperator, freshAddress, signedInState } from './support/real.js'
import { addByApi, control, fake } from './support/enroll.js'

// The screens of the enroll zone on the real console and its fake instances: the three steps of the add
// wizard in the six combinations of the grid, the rest in Atelier dark (en) and Atelier light (fr). The words
// differ by language: everything is found by structure, never by its text.

const PAIR = GRID.filter((c) => !c.phone && c.theme === 'atelier')
const dialog = (page) => page.locator('.dlg')
const submit = (page) => page.locator('.dlg footer button[type="submit"]')

/** Like shootGrid, on some combinations of the grid only. */
async function shootSome(browser, testInfo, combos, { screen, url, prepare, ready }) {
  const files = []
  for (const c of combos) {
    const name = shotName(screen, c)
    const context = await contextFor(browser, c)
    if (prepare) await prepare(context, c)
    const page = await context.newPage()
    const errors = watchErrors(page)
    await page.goto(url)
    if (ready) await ready(page, c)
    await page.evaluate(() => document.fonts.ready)
    await noHorizontalOverflow(page, name)
    const file = path.join(shotDir(testInfo), name)
    await page.screenshot({ path: file, fullPage: true })
    // a refusal the screen shows is an answer of the API, not an error of the page
    expect(errors.filter((e) => !/status of 4\d\d|status of 50\d/.test(e)), `${name}: console errors`).toEqual([])
    files.push(file)
    await context.close()
  }
  return files
}

async function session(baseURL) {
  const account = await enrolledOperator(baseURL)
  const state = await signedInState(baseURL, account)
  const prepare = async (context) => {
    await context.addCookies(state.cookies)
    await context.setExtraHTTPHeaders({ 'X-Forwarded-For': freshAddress() })
    await collectorNotStarted(context)
  }
  return { account, prepare }
}

async function step1(page, instance) {
  await expect(dialog(page)).toBeVisible()
  await page.locator('input[name="name"]').fill('Branch office 2')
  await page.locator('input[name="url"]').fill(instance.url)
  await page.locator('input[name="labels"]').fill('production, site:lyon')
}

async function step2(page, instance) {
  await step1(page, instance)
  await submit(page).click()
  await expect(page.locator('.add-wizard[data-step="2"] [data-fingerprint]')).toBeVisible()
}

async function step3(page, instance) {
  await step2(page, instance)
  await page.locator('input[name="fingerprint-confirmed"]').check()
  await submit(page).click()
  await expect(page.locator('input[name="api-key"]')).toBeVisible()
}

test('add wizard, three steps', async ({ browser }, testInfo) => {
  test.setTimeout(240000)
  const { prepare } = await session(testInfo.project.use.baseURL)
  const instance = fake(7)
  const shots = [
    await shootGrid(browser, testInfo, { screen: 'enroll-step1', url: '/instances/add', prepare, ready: (page) => step1(page, instance) }),
    await shootGrid(browser, testInfo, { screen: 'enroll-step2', url: '/instances/add', prepare, ready: (page) => step2(page, instance) }),
    await shootGrid(browser, testInfo, {
      screen: 'enroll-step3',
      url: '/instances/add',
      prepare,
      ready: async (page) => {
        await step3(page, instance)
        await page.locator('input[name="api-key"]').fill('ucm_ak_example_only_not_a_key')
      },
    }),
  ]
  expect(shots.flat()).toHaveLength(18)
})

test('add wizard, a blocking error and the warnings', async ({ browser }, testInfo) => {
  test.setTimeout(240000)
  const { account, prepare } = await session(testInfo.project.use.baseURL)
  const wide = fake(8)
  await control(`scopes ${wide.name} read:instance,write:apikeys`)
  const blocked = await shootSome(browser, testInfo, PAIR, {
    screen: 'enroll-blocked',
    url: '/instances/add',
    prepare,
    ready: async (page) => {
      await step3(page, wide)
      await page.locator('input[name="api-key"]').fill(wide.api_key)
      await page.locator('input[name="fresh-code"]').fill(account.backupCodes.shift())
      await submit(page).click()
      await expect(page.locator('.diag[data-diag="keyTooWide"]')).toBeVisible()
      await expect(submit(page)).toBeDisabled()
    },
  })
  const fakes = [fake(9), fake(10)]
  for (const f of fakes) await control(`scopes ${f.name} read:instance,read:settings`)
  const warned = await shootSome(browser, testInfo, PAIR, {
    screen: 'enroll-warnings',
    url: '/instances/add',
    prepare,
    ready: async (page, c) => {
      const instance = fakes[PAIR.indexOf(c)]
      await step3(page, instance)
      await page.locator('input[name="api-key"]').fill(instance.api_key)
      await page.locator('input[name="fresh-code"]').fill(account.backupCodes.shift())
      await submit(page).click()
      await expect(page.locator('.checks .check-line[data-tone="warn"]')).toHaveCount(2)
      await expect(page.locator('input[name="api-key"]')).toHaveCount(0)
    },
  })
  expect([...blocked, ...warned]).toHaveLength(4)
})

test('the four boxes of an instance', async ({ browser }, testInfo) => {
  test.setTimeout(240000)
  const baseURL = testInfo.project.use.baseURL
  const { account, prepare } = await session(baseURL)
  const other = await enrolledOperator(baseURL)
  const renewed = fake(11)
  const reinstalled = fake(12)
  const pki = await addByApi(baseURL, other, renewed, { name: 'Production PKI', labels: ['production', 'site:paris'] })
  const branch = await addByApi(baseURL, other, reinstalled, { name: 'Branch office', labels: ['site:lyon'] })
  await control(`new-cert ${renewed.name}`)
  await control(`identity ${reinstalled.name} 0d4e5c3b2a1908f7e6d5c4b3a2918070`)
  // the boxes open from the instance page: its More menu (edit, remove) and its Console link card (the key)
  const more = async (page, n) => {
    await page.locator('.more-menu > button').click()
    await page.locator('.more-menu [role="menuitem"]').nth(n).click()
  }
  /** Replace the key with `key`: the console refuses it and names what changed. */
  const replaceKey = async (page, key, diag) => {
    await page.locator('[data-card="link"] header button').click()
    await page.locator('.dlg input[name="api-key"]').fill(key)
    await page.locator('.dlg input[name="fresh-code"]').fill(account.backupCodes.shift())
    await submit(page).click()
    await page.locator(`.diag[data-diag="${diag}"] button`).click()
  }
  const shots = [
    await shootSome(browser, testInfo, PAIR, {
      screen: 'enroll-edit',
      url: `/instances/${pki.id}`,
      prepare,
      ready: async (page) => {
        await more(page, 0)
        await page.locator('.dlg input[name="url"]').fill('https://pki-new.example.com')
        await expect(page.locator('.dlg [data-url-change]')).toBeVisible()
      },
    }),
    await shootSome(browser, testInfo, PAIR, {
      screen: 'enroll-remove',
      url: `/instances/${pki.id}`,
      prepare,
      ready: async (page) => {
        await more(page, 1)
        await page.locator('.dlg input[name="confirm-name"]').fill('Production PKI')
        await expect(submit(page)).toBeDisabled()
      },
    }),
    await shootSome(browser, testInfo, PAIR, {
      screen: 'enroll-certificate',
      url: `/instances/${pki.id}`,
      prepare,
      ready: async (page) => {
        await replaceKey(page, renewed.api_key, 'tlsMismatch')
        await expect(page.locator('.dlg .cert-view')).toBeVisible()
        await expect(page.locator('.dlg [data-pin="presented"]')).not.toHaveText(await page.locator('.dlg [data-pin="confirmed"]').innerText())
      },
    }),
    await shootSome(browser, testInfo, PAIR, {
      screen: 'enroll-identity',
      url: `/instances/${branch.id}`,
      prepare,
      ready: async (page) => {
        await replaceKey(page, reinstalled.api_key, 'identity')
        await expect(page.locator('.dlg [data-id="reported"]')).toHaveText('0d4e5c3b2a1908f7e6d5c4b3a2918070')
      },
    }),
  ]
  expect(shots.flat()).toHaveLength(8)
})
