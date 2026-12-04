import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import { totpState } from './support/fleet.js'
import { freshAddress } from './support/real.js'

// The reports page on the real console in front of the simulated fleet (e2e/fleet): the catalogue of each role,
// the preview against the file the server produces, the refusal of a label outside the scope, the audit entry.
// fleet_operator is scoped to client:a (two instances); the administrator sees the whole fleet.
test.describe.configure({ mode: 'serial' })

const states = {}
test.beforeAll(async ({ baseURL }) => {
  states.admin = await totpState(baseURL, 'admin')
  states.fleet_operator = await totpState(baseURL, 'fleet_operator')
})

async function pageOf(browser, role) {
  const context = await browser.newContext({ storageState: states[role], extraHTTPHeaders: { 'X-Forwarded-For': freshAddress() }, acceptDownloads: true })
  return { context, page: await context.newPage() }
}

const card = (page, name) => page.getByRole('group', { name, exact: true })
const preview = (page) => page.locator('[data-card="preview"] .doc')

async function chooseScope(page, label) {
  await page.getByRole('button', { name: /Scope/ }).click()
  await page.locator('.scope-menu').getByRole('button', { name: new RegExp(label) }).click()
}

/** Downloads `format` of the report `name` and gives the saved file's path and the name the browser was given. */
async function download(page, name, format, testInfo) {
  const [file] = await Promise.all([
    page.waitForEvent('download'),
    card(page, name).getByRole('button', { name: `Download ${format}` }).click(),
  ])
  const path = testInfo.outputPath(file.suggestedFilename())
  await file.saveAs(path)
  return { path, name: file.suggestedFilename() }
}

/** The text of a PDF read back by pypdf (the reader of the server's own tests), runs of spaces folded. */
function pdfText(path) {
  const script = 'import sys, pypdf\nprint("\\n".join(p.extract_text() for p in pypdf.PdfReader(sys.argv[1]).pages))'
  return execFileSync(process.env.CONSOLE_E2E_PYTHON || 'python3', ['-c', script, path], { encoding: 'utf8' }).replace(/\s+/g, ' ')
}

/** A CSV of the server (RFC 4180) as blocks: the head, then one block per table (title, columns, rows). */
function csvBlocks(text) {
  const rows = []
  let row = []
  let cell = ''
  let quoted = false
  for (let i = 0; i < text.length; i += 1) {
    const c = text[i]
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') { cell += '"'; i += 1 } else if (c === '"') quoted = false
      else cell += c
    } else if (c === '"') quoted = true
    else if (c === ',') { row.push(cell); cell = '' } else if (c === '\n' || c === '\r') {
      if (c === '\r' && text[i + 1] === '\n') i += 1
      row.push(cell)
      rows.push(row)
      row = []
      cell = ''
    } else cell += c
  }
  const blocks = [[]]
  for (const r of rows) {
    if (r.length === 1 && r[0] === '') blocks.push([])
    else blocks.at(-1).push(r)
  }
  return blocks
}

const sum = (rows, index) => rows.reduce((a, r) => a + Number(r[index]), 0)
const fig = (n) => n.toLocaleString('en')

/** The measure lines the preview should show, computed from the CSV by the rules the page states. */
function figuresOfCsv(nature, text) {
  const [head, ...tables] = csvBlocks(text)
  const table = (title) => {
    const found = tables.find((t) => t[0][0] === title)
    return { columns: found[1], rows: found.slice(2) }
  }
  const field = (label) => head.find((r) => r[0] === label)?.[1]
  if (nature === 'backup_evidence') {
    const { columns, rows } = table('Summary by instance')
    const whole = sum(rows, 3) + sum(rows, 4) + sum(rows, 5) + sum(rows, 6)
    return [['Backup objective applied', field('Backup objective applied')], ['Days with a backup within objective', `${fig(sum(rows, 3))} / ${fig(whole)}`],
      [columns[4], fig(sum(rows, 4))], [columns[5], fig(sum(rows, 5))], ['Days without a measure', fig(sum(rows, 6))]]
  }
  if (nature === 'release_currency') {
    const { columns, rows } = table('Days on the current version')
    const whole = sum(rows, 2) + sum(rows, 3) + sum(rows, 4) + sum(rows, 5)
    return [['Days on the current release', `${fig(sum(rows, 2))} / ${fig(whole)}`], [columns[3], fig(sum(rows, 3))], [columns[4], fig(sum(rows, 4))],
      ['Days without a measure', fig(sum(rows, 5))]]
  }
  const { columns, rows } = table('Posture at the end of the period')
  const [first, last] = field('Period').match(/\d{4}-\d{2}-\d{2}/g).map((d) => Date.parse(`${d}T00:00:00Z`))
  const whole = Number(field('Instances')) * ((last - first) / 86400000 + 1)
  const changes = tables.find((t) => t[0][0].startsWith('Changes since'))
  // the file writes the date and the instance of the nearest end, the preview the date alone
  const nearest = field('Nearest authority expiry')
  const day = /\d{4}-\d{2}-\d{2}/.exec(nearest)
  const dated = day ? new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(`${day[0]}T00:00:00Z`)) : nearest
  return [['Availability over the month', field('Availability over the month')], ['Authorities', field('Authorities')], ['Nearest authority expiry', dated],
    ['Days with a backup within objective', field('Days with a backup within objective')], ['Days on the current release', field('Days on the current release')],
    [columns[3], `${fig(sum(rows, 3))} / ${fig(whole)}`], ['Days without a measure', fig(whole - sum(rows, 3))], [changes[0][0], fig(changes.length - 2)]]
}

const previewLines = (page) => preview(page).locator('tr').evaluateAll((rows) => rows.map((r) => [...r.querySelectorAll('td')].map((c) => c.textContent)))

test('downloads the fleet posture PDF and its text holds the scope line', async ({ browser }, testInfo) => {
  const { context, page } = await pageOf(browser, 'fleet_operator')
  try {
    await page.goto('/reports?kind=fleet_posture')
    const period = page.getByRole('combobox', { name: 'Period' })
    const month = await period.inputValue()
    const line = preview(page).locator('[data-line="scope"]')
    await expect(line).toHaveText(/^Scope client:a · \w+ \d{4} · 2 instances$/)
    const saved = await download(page, 'Fleet posture', 'PDF', testInfo)
    expect(saved.name).toBe(`fleet_posture-${month}.pdf`)
    const text = pdfText(saved.path)
    // the scope, the month and the count of the preview's line, as the file writes them
    expect(text).toContain('Fleet posture')
    expect(text).toContain('Label client:a')
    expect(text).toContain(`${month}-01 to ${month}-`)
    expect(text).toMatch(/Instances\s*2\b/)
    expect(text).not.toContain('Whole fleet')
    for (const other of ['Production PKI', 'Client B', 'Staging']) expect(text).not.toContain(other)
  } finally {
    await context.close()
  }
})

test('the CSV holds the same figures as the preview', async ({ browser }, testInfo) => {
  const { context, page } = await pageOf(browser, 'admin')
  try {
    await page.goto('/reports')
    // a label narrower than the administrator's whole fleet, and the month under way, which the collector measured
    await chooseScope(page, 'client:a')
    const period = page.getByRole('combobox', { name: 'Period' })
    await period.selectOption({ index: 0 })
    for (const [nature, name] of [['fleet_posture', 'Fleet posture'], ['backup_evidence', 'Backup evidence'], ['release_currency', 'Release currency']]) {
      await card(page, name).getByRole('button', { name, exact: true }).click()
      await expect(preview(page).getByRole('heading', { level: 4 })).toHaveText(`${name} report`)
      await expect(preview(page).locator('[data-line="scope"]')).toHaveText(/^Scope client:a · .+ · 2 instances$/)
      await expect(preview(page).locator('tr').first()).toBeVisible()
      const shown = await previewLines(page)
      const saved = await download(page, name, 'CSV', testInfo)
      const expected = figuresOfCsv(nature, readFileSync(saved.path, 'utf8'))
      // the collector polls on: the availability of the file, produced a moment later, may have moved on
      const moving = (lines) => lines.map(([label, value]) => (label === 'Availability over the month' ? [label, /^(\d+ % over [\d.]+ of \d+ instance-days|Not measured)$/.test(value)] : [label, value]))
      expect(moving(shown), nature).toEqual(moving(expected))
      // the collector measured today: some day of the month under way has a measure
      const whole = shown.find(([, value]) => / \/ /.test(value))[1].split(' / ')[1]
      expect(shown.find(([label]) => label === 'Days without a measure')[1], nature).not.toBe(whole)
    }
  } finally {
    await context.close()
  }
})

test('an operator scoped to a label cannot pick another label', async ({ browser }) => {
  const { context, page } = await pageOf(browser, 'fleet_operator')
  try {
    await page.goto('/reports')
    await expect(preview(page).locator('[data-line="scope"]')).toContainText('Scope client:a')
    await page.getByRole('button', { name: /Scope/ }).click()
    await expect(page.locator('.scope-menu button > span:first-child')).toHaveText(['client:a'])
    await page.keyboard.press('Escape')
    // asked anyway, another label is refused by the console, and the page says so
    const refused = await page.evaluate(async () => {
      const { data } = await (await fetch('/api/v1/auth/session')).json()
      const res = await fetch('/api/v1/reports/fleet_posture', {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': data.csrf_token },
        body: JSON.stringify({ format: 'csv', scope: 'env:production' }),
      })
      return [res.status, (await res.json()).error.code]
    })
    expect(refused).toEqual([404, 'unknown_scope'])
    await page.route(/\/api\/v1\/reports\/expiry_forecast\/preview/, (route) => {
      const url = new URL(route.request().url())
      url.searchParams.set('scope', 'env:production')
      return route.continue({ url: url.toString() })
    })
    await card(page, 'Expiry forecast').getByRole('button', { name: 'Expiry forecast', exact: true }).click()
    await expect(page.locator('[data-card="preview"]').getByRole('alert')).toHaveText('No such label in your scope: the console refused the report.')
  } finally {
    await context.close()
  }
})

test('console activity is offered to an admin only', async ({ browser }) => {
  const operator = await pageOf(browser, 'fleet_operator')
  const admin = await pageOf(browser, 'admin')
  try {
    await operator.page.goto('/reports?kind=console_activity')
    await expect(card(operator.page, 'Fleet posture')).toBeVisible()
    await expect(operator.page.locator('[data-report]')).toHaveCount(4)
    await expect(card(operator.page, 'Console activity')).toHaveCount(0)
    // the query asked for it: the operator gets the first report of its catalogue
    await expect(preview(operator.page).getByRole('heading', { level: 4 })).toHaveText('Fleet posture report')
    const status = await operator.page.evaluate(async () => (await fetch('/api/v1/reports/console_activity/preview')).status)
    expect(status).toBe(403)
    await admin.page.goto('/reports?kind=console_activity')
    await expect(admin.page.locator('[data-report]')).toHaveCount(5)
    await expect(preview(admin.page).getByRole('heading', { level: 4 })).toHaveText('Console activity report')
    await expect(preview(admin.page).locator('[data-measure="chain"] td').nth(1)).toHaveText('Verified, no fault found')
  } finally {
    await operator.context.close()
    await admin.context.close()
  }
})

test('generation appears in the audit log', async ({ browser }, testInfo) => {
  const { context, page } = await pageOf(browser, 'admin')
  try {
    await page.goto('/reports?kind=release_currency')
    await expect(preview(page).getByRole('heading', { level: 4 })).toHaveText('Release currency report')
    await download(page, 'Release currency', 'CSV', testInfo)
    await page.goto('/audit')
    const row = page.getByRole('row').filter({ hasText: 'Generated report “Release currency”' }).first()
    await expect(row).toBeVisible()
    await expect(row).toContainText('Succeeded')
  } finally {
    await context.close()
  }
})
