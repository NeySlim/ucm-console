import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import Audit from './index.jsx'
import { ACTIONS, actionLabel } from './actions.js'
import i18n from '../../i18n/index.js'
import { fakeApi, ok } from '../admin/testing.js'
import { renderWithSession } from '../../test-utils.jsx'

afterEach(() => vi.unstubAllGlobals())

const entry = (rank, action, result, extra = {}) => ({
  rank, at: `2026-12-02T23:${String(10 + rank).padStart(2, '0')}:00.000Z`, actor: '1', role: 'console_admin', address: '198.51.100.31',
  user_agent: 'Firefox', action, result, instance_id: null, instance_name: null, details: null,
  prev_hash: `${rank - 1}`.padStart(64, '0'), hash: `${rank}`.padStart(64, 'a'), ...extra,
})
const ENTRIES = [
  entry(4, 'operator_created', 'ok', { details: { operator_id: 2, username: 'sortega', role: 'fleet_operator' } }),
  entry(3, 'out_of_scope', 'refused', { actor: '2', instance_id: '7', instance_name: 'Lab cluster' }),
  entry(2, 'sign_in_failed', 'failed', { actor: 'system', details: { note: '<img src=x onerror=alert(1)>' }, user_agent: '<b>curl</b>' }),
  entry(1, 'sign_in', 'ok'),
]

/** GET /audit filters as the server does; verify answers each of `verdicts` in turn. */
function server(verdicts = []) {
  const queue = [...verdicts]
  return fakeApi((c) => {
    if (c.path === '/operators') return ok([{ id: 1, username: 'dmoreau' }, { id: 2, username: 'sortega' }])
    if (c.path === '/instances') return ok({ instances: [{ id: 7, name: 'Lab cluster' }], total: 1 })
    if (c.path === '/audit') {
      const found = ENTRIES.filter((e) => (!c.query.action || e.action === c.query.action) && (!c.query.result || e.result === c.query.result))
      return ok({ entries: found, total: found.length, page: 1, per_page: 50 })
    }
    if (c.path === '/audit/verify' && c.method === 'POST') return ok(queue.shift())
    const rank = c.path.match(/^\/audit\/(\d+)$/)?.[1]
    if (rank) return ok(ENTRIES.find((e) => e.rank === Number(rank)))
    return null
  })
}

async function open(verdicts) {
  const api = server(verdicts)
  vi.stubGlobal('fetch', api.fetch)
  renderWithSession(<Audit />, { path: '/audit' })
  await screen.findByText('Operator created')
  return api
}

const actionsShown = () => screen.getAllByRole('row').slice(1).map((r) => within(r).getAllByRole('cell')[2].textContent)

describe('Audit log', () => {
  it('lists the entries with their operator, target and outcome', async () => {
    await open()
    expect(screen.getByRole('heading', { level: 1, name: 'Audit log' })).toBeInTheDocument()
    expect(screen.getByText('4 entries')).toBeInTheDocument()
    const rows = screen.getAllByRole('row')
    expect(within(rows[1]).getAllByRole('cell').map((c) => c.textContent).slice(1)).toEqual(['dmoreau', 'Operator created', 'sortega', 'Succeeded', '198.51.100.31'])
    expect(within(rows[2]).getAllByRole('cell').map((c) => c.textContent).slice(1, 5)).toEqual(['sortega', 'Request outside scope', 'Lab cluster', 'Refused'])
    expect(within(rows[3]).getAllByRole('cell')[4]).toHaveTextContent('Failed')
  })

  it('filters by action and result', async () => {
    const api = await open()
    fireEvent.change(screen.getByRole('combobox', { name: 'Action' }), { target: { value: 'sign_in_failed' } })
    await waitFor(() => expect(actionsShown()).toEqual(['Failed sign-in']))
    expect(api.calls.at(-1).query).toMatchObject({ action: 'sign_in_failed', page: '1' })
    fireEvent.change(screen.getByRole('combobox', { name: 'Action' }), { target: { value: '' } })
    fireEvent.change(screen.getByRole('combobox', { name: 'Outcome' }), { target: { value: 'refused' } })
    await waitFor(() => expect(actionsShown()).toEqual(['Request outside scope']))
    expect(api.calls.at(-1).query).toMatchObject({ result: 'refused' })
    expect(api.calls.at(-1).query.action).toBeUndefined()
    fireEvent.change(screen.getByRole('combobox', { name: 'Action' }), { target: { value: 'sign_in' } })
    expect(await screen.findByText('No entry matches')).toBeInTheDocument()
    expect(api.calls.filter((c) => c.path === '/audit').every((c) => c.query.scope === undefined)).toBe(true)
  })

  it('chain verified and chain broken states', async () => {
    await open([{ valid: true, count: 4, first_bad_rank: null, reason: null }, { valid: false, count: 1, first_bad_rank: 2, reason: 'hash' }])
    fireEvent.click(screen.getByRole('button', { name: 'Verify the chain' }))
    expect(await screen.findByText('Chain intact: 4 entries verified.')).toBeInTheDocument()
    expect(screen.getByText('Chain verified up to the last entry.')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Verify the chain' }))
    const broken = await screen.findByRole('alert')
    expect(broken).toHaveTextContent('Chain broken at entry 2: the entry or the one before it was altered.')
    expect(broken).toHaveClass('bad')
    expect(screen.queryByText(/Chain intact/)).toBeNull()
    expect(screen.queryByText('Chain verified up to the last entry.')).toBeNull()
    fireEvent.click(within(broken).getByRole('button'))
    expect(await screen.findByRole('dialog', { name: '#2 Failed sign-in' })).toBeInTheDocument()
  })

  it('entry detail is text', async () => {
    await open()
    fireEvent.click(screen.getByRole('button', { name: 'Failed sign-in' }))
    const dialog = screen.getByRole('dialog', { name: '#2 Failed sign-in' })
    expect(within(dialog).getByText(/<img src=x onerror=alert\(1\)>/)).toBeInTheDocument()
    expect(within(dialog).getByText('<b>curl</b>')).toBeInTheDocument()
    expect(dialog.querySelector('img, b:not(.nm)')).toBeNull()
    expect(within(dialog).getByText('2'.padStart(64, 'a'))).toBeInTheDocument()
    expect(within(dialog).getByText('1'.padStart(64, '0'))).toBeInTheDocument()
    expect(within(dialog).getByText('Chain hash')).toBeInTheDocument()
    expect(within(dialog).getByText('Previous hash')).toBeInTheDocument()
  })

  it('no edit or delete control', async () => {
    const api = await open([{ valid: true, count: 4 }])
    fireEvent.click(screen.getByRole('button', { name: 'Verify the chain' }))
    await screen.findByText('Chain intact: 4 entries verified.')
    fireEvent.click(screen.getByRole('button', { name: 'Operator created' }))
    await screen.findByRole('dialog')
    const controls = [...screen.queryAllByRole('button'), ...screen.queryAllByRole('link'), ...screen.queryAllByRole('textbox')]
    const names = controls.map((c) => `${c.getAttribute('aria-label') || ''} ${c.textContent}`.trim())
    expect(names.filter((n) => /edit|delete|remove|modify|change|save|clear/i.test(n))).toEqual([])
    expect(screen.getByRole('link', { name: 'Export the log' })).toHaveAttribute('href', '/api/v1/audit/export.csv')
    expect(screen.getByRole('link', { name: 'JSON' })).toHaveAttribute('href', '/api/v1/audit/export.json')
    expect(api.writes().map((c) => `${c.method} ${c.path}`)).toEqual(['POST /audit/verify'])
  })

  it('every action of the vocabulary has its words in each language', async () => {
    // vitest runs from frontend/: the server's vocabulary as audit_sink.ACTIONS writes it
    const sink = readFileSync(path.resolve(process.cwd(), '../backend/ucm_console/audit_sink.py'), 'utf8')
    const server = [.../^ACTIONS = frozenset\(\{([\s\S]*?)\}\)/m.exec(sink)[1].matchAll(/"([a-z_]+)"/g)].map((m) => m[1])
    expect(server.length).toBeGreaterThan(30)
    expect([...ACTIONS].sort()).toEqual([...server].sort())
    for (const lang of ['en', 'fr']) {
      const t = i18n.getFixedT(lang)
      const words = ACTIONS.map((a) => actionLabel(t, a, null))
      expect(ACTIONS.filter((a, i) => !words[i] || words[i] === a)).toEqual([])
      expect(new Set(words).size).toBe(ACTIONS.length)
    }
  })

  it('a generated report is named by its title in the interface\'s language', async () => {
    // the server writes the nature of the report it produced (backend reports/routes.py)
    const details = { nature: 'fleet_posture', scope: 'client:a', period: '2026-11', format: 'pdf', instances: 2 }
    expect(actionLabel(i18n.getFixedT('en'), 'report_generated', details)).toBe('Generated report “Fleet posture”')
    expect(actionLabel(i18n.getFixedT('fr'), 'report_generated', details)).toBe('Production du rapport « Posture du parc »')
    // a nature this interface does not know is written as the server sent it
    expect(actionLabel(i18n.getFixedT('en'), 'report_generated', { nature: 'later_report' })).toBe('Generated report “later_report”')
    // the action filter names no report: a generic label, never an empty pair of quotes
    expect(actionLabel(i18n.getFixedT('en'), 'report_generated', null)).toBe('Generated a report')
    expect(actionLabel(i18n.getFixedT('en'), 'report_generated', {})).toBe('Generated a report')
  })

  it('outcome on a tinted pill, target as a chip, the instance one leading to it', async () => {
    await open()
    const cellsOf = (rank) => within(screen.getAllByRole('row')[5 - rank]).getAllByRole('cell')
    expect(cellsOf(4)[4].querySelector('.pill')).toHaveClass('s-ok')
    expect(cellsOf(2)[4].querySelector('.pill')).toHaveClass('s-warn')
    expect(cellsOf(3)[4].querySelector('.pill')).toHaveClass('s-bad')
    expect(within(cellsOf(3)[3]).getByRole('link', { name: 'Lab cluster' })).toHaveAttribute('href', '/instances/7')
    expect(cellsOf(3)[3].querySelector('a.chip')).not.toBeNull()
    expect(cellsOf(4)[3].querySelector('.chip')).toHaveTextContent('sortega')
    // no target: no empty chip
    expect(cellsOf(1)[3].querySelector('.chip')).toBeNull()
  })

  it('the target of a removed instance is a plain chip, never a link to nothing', async () => {
    const api = fakeApi((c) => {
      if (c.path === '/operators') return ok([])
      if (c.path === '/instances') return ok({ instances: [{ id: 7, name: 'Lab cluster' }], total: 1 })
      if (c.path === '/audit') {
        return ok({ entries: [entry(2, 'out_of_scope', 'refused', { instance_id: '9', instance_name: 'Old box' }), entry(1, 'out_of_scope', 'refused', { instance_id: '7', instance_name: 'Lab cluster' })], total: 2, page: 1, per_page: 50 })
      }
      return null
    })
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Audit />, { path: '/audit' })
    await screen.findByRole('link', { name: 'Lab cluster' })
    const chip = screen.getByText('Old box').closest('.chip')
    expect(chip.tagName).toBe('SPAN')
    expect(screen.queryByRole('link', { name: 'Old box' })).toBeNull()
  })

  it('the console itself and its command line are named, not written as codes', async () => {
    const api = fakeApi((c) => {
      if (c.path === '/operators') return ok([])
      if (c.path === '/audit') return ok({ entries: [entry(2, 'sign_in_failed', 'failed', { actor: 'system' }), entry(1, 'operator_created', 'ok', { actor: 'cli' })], total: 2, page: 1, per_page: 50 })
      return null
    })
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Audit />, { path: '/audit' })
    await screen.findByText('Operator created')
    const operators = screen.getAllByRole('row').slice(1).map((r) => within(r).getAllByRole('cell')[1].textContent)
    expect(operators).toEqual(['Console', 'Command line'])
  })

  it('French names each action in the nominal form', () => {
    const fr = i18n.getFixedT('fr')
    expect(['alert_acknowledged', 'settings_changed', 'objectives_changed', 'poll_requested', 'report_generated'].map((a) => actionLabel(fr, a, null)))
      .toEqual(['Prise en compte d’une alerte', 'Réglage de la console modifié', 'Objectif de sauvegarde modifié', 'Interrogation d’une instance à la demande', 'Production d’un rapport'])
  })

  it('an entry of the log shows the words of its action', async () => {
    const api = fakeApi((c) => {
      if (c.path === '/operators') return ok([])
      if (c.path === '/audit') return ok({ entries: [entry(2, 'second_factor_enrolled', 'ok'), entry(1, 'password_accepted', 'ok')], total: 2, page: 1, per_page: 50 })
      return null
    })
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Audit />, { path: '/audit' })
    await screen.findByText('Password accepted')
    expect(actionsShown()).toEqual(['Second factor set up', 'Password accepted'])
  })

  it('the CSV export carries the current filter', async () => {
    await open()
    const csv = () => screen.getByRole('link', { name: 'Export the log' }).getAttribute('href')
    expect(csv()).toBe('/api/v1/audit/export.csv')
    fireEvent.change(screen.getByRole('combobox', { name: 'Action' }), { target: { value: 'sign_in_failed' } })
    fireEvent.change(screen.getByRole('combobox', { name: 'Outcome' }), { target: { value: 'failed' } })
    fireEvent.change(screen.getByRole('searchbox', { name: 'Operator, action, instance…' }), { target: { value: 'x&y' } })
    await waitFor(() => expect(csv()).toBe('/api/v1/audit/export.csv?q=x%26y&action=sign_in_failed&result=failed'))
    // the JSON export is the whole chain, the form that verifies on its own
    expect(screen.getByRole('link', { name: 'JSON' })).toHaveAttribute('href', '/api/v1/audit/export.json')
  })

  it('the verification counts the whole log, not the filtered page', async () => {
    const api = fakeApi((c) => {
      if (c.path === '/operators') return ok([])
      if (c.path === '/audit') {
        const found = ENTRIES.filter((e) => !c.query.action || e.action === c.query.action)
        return ok({ entries: found.slice(0, Number(c.query.per_page)), total: found.length, page: 1, per_page: Number(c.query.per_page) })
      }
      if (c.path === '/audit/verify') return new Promise(() => {})
      return null
    })
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Audit />, { path: '/audit' })
    await screen.findByText('Operator created')
    fireEvent.change(screen.getByRole('combobox', { name: 'Action' }), { target: { value: 'sign_in' } })
    await waitFor(() => expect(screen.getByText('1 entry')).toBeInTheDocument())
    fireEvent.click(screen.getByRole('button', { name: 'Verify the chain' }))
    expect(await screen.findByText('Verifying the 4 entries of the chain…')).toBeInTheDocument()
    expect(screen.queryByText(/Verifying 0/)).toBeNull()
  })
})

