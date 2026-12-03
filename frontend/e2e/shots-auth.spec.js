import { expect, test } from '@playwright/test'
import { shootGrid } from './support/shots.js'
import { apiContext, call, collectorNotStarted, createOperator, enrolledOperator, freshAddress, passwordStep, PASSWORD, shareSession, signedInState, stepNow, totpAt } from './support/real.js'

// The screens of the auth zone on the real console, in the six combinations of the grid. The words differ
// by language: the steps are found by structure, never by their text.
const h1 = (page) => expect(page.locator('h1')).toBeVisible()

/** A browser context in the given step of a sign-in: `second_factor`, or `enrollment` past the password. */
async function pending(context, baseURL, account, { enroll = false } = {}) {
  const address = freshAddress()
  const api = await apiContext(baseURL, address)
  try {
    const { csrf } = await passwordStep(api, account)
    if (enroll) await call(api, 'POST', '/auth/enroll/password', { data: { new_password: PASSWORD }, csrf })
    await shareSession(context, api, address)
  } finally {
    await api.dispose()
  }
}

test('sign-in', async ({ browser }, testInfo) => {
  const files = await shootGrid(browser, testInfo, {
    screen: 'sign-in',
    url: '/sign-in',
    prepare: (context) => context.setExtraHTTPHeaders({ 'X-Forwarded-For': freshAddress() }),
    ready: async (page) => {
      await h1(page)
      await expect(page.locator('input[name="username"]')).toBeVisible()
    },
  })
  expect(files).toHaveLength(6)
})

test('second factor', async ({ browser }, testInfo) => {
  const baseURL = testInfo.project.use.baseURL
  const account = await enrolledOperator(baseURL)
  const files = await shootGrid(browser, testInfo, {
    screen: 'second-factor',
    url: '/sign-in',
    prepare: (context) => pending(context, baseURL, account),
    ready: (page) => expect(page.locator('input[name="code"]')).toBeVisible(),
  })
  expect(files).toHaveLength(6)
})

test('first access: the key, then the backup codes', async ({ browser }, testInfo) => {
  test.setTimeout(120000)
  const baseURL = testInfo.project.use.baseURL
  const secretStep = await shootGrid(browser, testInfo, {
    screen: 'first-sign-in-secret',
    url: '/sign-in',
    prepare: (context) => pending(context, baseURL, createOperator(), { enroll: true }),
    ready: async (page) => {
      await expect(page.locator('.qr img')).toBeVisible()
      await expect(page.locator('code.secret')).not.toBeEmpty()
    },
  })
  const codesStep = await shootGrid(browser, testInfo, {
    screen: 'first-sign-in-codes',
    url: '/sign-in',
    prepare: (context) => pending(context, baseURL, createOperator(), { enroll: true }),
    ready: async (page) => {
      await expect(page.locator('.qr img')).toBeVisible()
      const secret = await page.locator('code.secret').getAttribute('data-secret')
      await page.locator('input[name="code"]').fill(totpAt(secret, stepNow()))
      await page.locator('.enroll-confirm button[type="submit"]').click()
      await expect(page.locator('.codes-list li')).toHaveCount(10)
    },
  })
  expect([...secretStep, ...codesStep]).toHaveLength(12)
})

test('my account, the step-up dialog and the shell', async ({ browser }, testInfo) => {
  const baseURL = testInfo.project.use.baseURL
  const account = await enrolledOperator(baseURL)
  test.setTimeout(180000)
  // two open sessions: the one of the enrolment, and the one the captures share
  const state = await signedInState(baseURL, account)
  const prepare = async (context) => {
    await context.addCookies(state.cookies)
    await context.setExtraHTTPHeaders({ 'X-Forwarded-For': freshAddress() })
    await collectorNotStarted(context)
  }
  const shots = [
    await shootGrid(browser, testInfo, { screen: 'account', url: '/account', prepare, ready: (page) => expect(page.locator('.sessions li')).toHaveCount(2) }),
    await shootGrid(browser, testInfo, {
      screen: 'step-up',
      url: '/account',
      prepare,
      ready: async (page) => {
        await page.locator('button:has(svg[data-icon="refresh"])').click()
        await expect(page.locator('.dlg input[name="fresh-code"]')).toBeFocused()
      },
    }),
    await shootGrid(browser, testInfo, { screen: 'overview-real', url: '/overview', prepare, ready: h1 }),
  ]
  expect(shots.flat()).toHaveLength(18)
})
