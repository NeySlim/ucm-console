import path from 'node:path'
import { expect } from '@playwright/test'

// The common grid of the captures (the mockup's): four desktop combinations at 1440 px, two at 390 px.
// Files are named as the mockup's, `<screen>-<theme>-<mode>-<language>[-390].png`, in test-results/shots/.
export const GRID = [
  { theme: 'atelier', mode: 'dark', lang: 'en', phone: false },
  { theme: 'atelier', mode: 'light', lang: 'fr', phone: false },
  { theme: 'aurore', mode: 'dark', lang: 'fr', phone: false },
  { theme: 'aurore', mode: 'light', lang: 'en', phone: false },
  { theme: 'atelier', mode: 'light', lang: 'en', phone: true },
  { theme: 'aurore', mode: 'dark', lang: 'fr', phone: true },
]
export const DESKTOP = { viewport: { width: 1440, height: 900 } }
export const PHONE = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 }

// the rail's count of open alerts: specs of the fleet open and close alerts in an order that varies
export const alertsCount = (page) => page.locator('a[href="/alerts"] .cnt')

export const shotName = (screen, c) => `${screen}-${c.theme}-${c.mode}-${c.lang}${c.phone ? '-390' : ''}.png`
export const shotDir = (testInfo) => path.join(testInfo.project.outputDir, 'shots')

/** Collects console errors and uncaught exceptions of `page` (a CSP violation is a console error). */
export function watchErrors(page) {
  const errors = []
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  page.on('pageerror', (e) => errors.push(String(e)))
  return errors
}

/** A browser context in combination `c`: viewport, and theme, mode and language as the operator chose them. */
export async function contextFor(browser, c, at = new Date()) {
  // motion off and the page's clock stopped at `at` (the moment of the run): two runs differ by the date only
  const context = await browser.newContext({ ...(c.phone ? PHONE : DESKTOP), reducedMotion: 'reduce' })
  await context.clock.setFixedTime(at)
  await context.addInitScript(([theme, mode, lang]) => {
    try {
      localStorage.setItem('ucm-console-theme-family', theme)
      localStorage.setItem('ucm-console-theme-mode', mode)
      localStorage.setItem('ucm-console-language', lang)
    } catch {
      // the page still opens in its defaults
    }
  }, [c.theme, c.mode, c.lang])
  return context
}

export async function noHorizontalOverflow(page, label) {
  const [scroll, inner] = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth])
  expect(scroll, `${label}: horizontal overflow`).toBeLessThanOrEqual(inner)
}

/**
 * Takes `screen` at `url` in the six combinations. `prepare(context, c)` sets up the API (static mode),
 * `ready(page, c)` waits for the screen and may open what the capture shows; `mask(page)` lists the locators of
 * the date zone, painted over so that two runs compare equal; `at` stops the page's clock at one instant for every
 * capture (the moment of each context otherwise).
 */
export async function shootGrid(browser, testInfo, { screen, url, prepare, ready, mask, fullPage = true, at }) {
  const files = []
  for (const c of GRID) {
    const name = shotName(screen, c)
    const context = await contextFor(browser, c, at)
    if (prepare) await prepare(context, c)
    const page = await context.newPage()
    const errors = watchErrors(page)
    await page.goto(url)
    if (ready) await ready(page, c)
    await page.evaluate(() => document.fonts.ready)
    await noHorizontalOverflow(page, name)
    const file = path.join(shotDir(testInfo), name)
    await page.screenshot({ path: file, fullPage, animations: 'disabled', caret: 'hide', mask: mask ? mask(page) : [] })
    expect(errors, `${name}: console errors`).toEqual([])
    files.push(file)
    await context.close()
  }
  return files
}
