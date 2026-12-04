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
