import { existsSync, readdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { staticApi } from './support/static.js'
import { DESKTOP, PHONE, noHorizontalOverflow, watchErrors } from './support/shots.js'

// The languages the console offers: those with a folder of strings (check-i18n, run with --all, says all ten are complete)
const LOCALES = fileURLToPath(new URL('../src/i18n/locales/', import.meta.url))
const ALL = ['en', 'fr', 'de', 'es', 'it', 'ja', 'pt', 'ru', 'uk', 'zh']
const LANGS = ALL.filter((l) => existsSync(`${LOCALES}${l}`) && readdirSync(`${LOCALES}${l}`).length > 0)
const PAGES = ['/overview', '/instances', '/backups']
// what a missing string shows: the key itself, with or without its zone
const RAW_KEY = /\b(shell|common|auth|overview|posture|instances|enroll|alerts|admin|audit|reports)[:.][A-Za-z_]+(\.[A-Za-z_]+)+/

async function open(browser, lang, size, url) {
  const context = await browser.newContext({ ...size, reducedMotion: 'reduce' })
  await context.addInitScript((code) => localStorage.setItem('ucm-console-language', code), lang)
  await staticApi(context)
  const page = await context.newPage()
  const errors = watchErrors(page)
  await page.goto(url)
  await expect(page.locator('html')).toHaveAttribute('lang', lang)
  await expect(page.locator('main h1').first()).toBeVisible()
  await page.evaluate(() => document.fonts.ready)
  return { context, page, errors }
}

for (const lang of LANGS) {
  test(`each language renders the overview without a raw key: ${lang}`, async ({ browser }) => {
    const { context, page, errors } = await open(browser, lang, DESKTOP, '/overview')
    await expect(page.locator('.matrix a.nm').first()).toBeVisible()
    const text = await page.evaluate(() => document.body.innerText)
    expect(text.match(RAW_KEY)?.[0] ?? null).toBeNull()
    expect(errors).toEqual([])
    await context.close()
  })

  test(`no horizontal overflow at 1440 and 390 in each language: ${lang}`, async ({ browser }) => {
    for (const [size, name] of [[DESKTOP, '1440'], [PHONE, '390']]) {
      for (const url of PAGES) {
        const { context, page } = await open(browser, lang, size, url)
        await noHorizontalOverflow(page, `${lang} ${name} ${url}`)
        await context.close()
      }
    }
  })
}

test('the language menu offers exactly the languages that have strings', async ({ page }) => {
  await staticApi(page)
  await page.goto('/overview')
  await page.getByRole('button', { name: /^Account:/ }).click()
  const names = await page.locator('.menu .choices').last().getByRole('button').allInnerTexts()
  expect(names).toHaveLength(LANGS.length)
})

// Ten names side by side overlapped: each choice keeps its whole name, inside the menu, apart from the others.
for (const [size, width] of [[DESKTOP, '1440'], [PHONE, '390']]) {
  test(`the language choices do not overlap, account menu and sign-in menu: ${width}`, async ({ browser }) => {
    for (const [state, opener] of [['active', /^Account:/], ['anonymous', 'Theme, Language']]) {
      const context = await browser.newContext({ ...size, reducedMotion: 'reduce' })
      await staticApi(context, { state })
      const page = await context.newPage()
      await page.goto(state === 'active' ? '/overview' : '/sign-in')
      await page.getByRole('button', { name: opener }).click()
      const group = page.locator('.menu .choices').last()
      const boxes = await group.getByRole('button').evaluateAll((buttons) => buttons.map((b) => {
        const r = b.getBoundingClientRect()
        const menu = b.closest('.menu').getBoundingClientRect()
        return { name: b.textContent, x: r.left, y: r.top, r: r.right, b: r.bottom, whole: b.scrollWidth <= b.clientWidth, inside: r.left >= menu.left && r.right <= menu.right }
      }))
      expect(boxes).toHaveLength(LANGS.length)
      for (const [i, a] of boxes.entries()) {
        expect(a.whole && a.inside, `${state} ${width}: ${a.name} cut or outside the menu`).toBe(true)
        for (const z of boxes.slice(i + 1)) {
          const apart = a.r <= z.x || z.r <= a.x || a.b <= z.y || z.b <= a.y
          expect(apart, `${state} ${width}: ${a.name} overlaps ${z.name}`).toBe(true)
        }
      }
      await context.close()
    }
  })
}
