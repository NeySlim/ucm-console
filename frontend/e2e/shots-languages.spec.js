import path from 'node:path'
import { existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { staticApi } from './support/static.js'
import { DESKTOP, noHorizontalOverflow, shotDir } from './support/shots.js'

// Overview and Instances, Atelier dark at 1440 px, in each language beyond en and fr that has strings
const LOCALES = fileURLToPath(new URL('../src/i18n/locales/', import.meta.url))
const OTHERS = ['de', 'es', 'it', 'ja', 'pt', 'ru', 'uk', 'zh'].filter((l) => existsSync(`${LOCALES}${l}`))

for (const lang of OTHERS) {
  test(`overview and instances in ${lang}`, async ({ browser }, testInfo) => {
    const context = await browser.newContext({ ...DESKTOP, reducedMotion: 'reduce' })
    await context.addInitScript(([code]) => {
      localStorage.setItem('ucm-console-theme-family', 'atelier')
      localStorage.setItem('ucm-console-theme-mode', 'dark')
      localStorage.setItem('ucm-console-language', code)
    }, [lang])
    await staticApi(context)
    const page = await context.newPage()
    for (const screen of ['overview', 'instances']) {
      await page.goto(`/${screen}`)
      await expect(page.locator('html')).toHaveAttribute('lang', lang)
      await expect(page.locator('main h1').first()).toBeVisible()
      await page.evaluate(() => document.fonts.ready)
      await noHorizontalOverflow(page, `${lang} ${screen}`)
      await page.screenshot({ path: path.join(shotDir(testInfo), `${screen}-atelier-dark-${lang}.png`), fullPage: true, animations: 'disabled', caret: 'hide' })
    }
    await context.close()
  })
}
