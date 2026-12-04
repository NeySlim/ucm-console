import { screen, within } from '@testing-library/react'
import Backups from './index.jsx'
import { fakeApi, ok } from '../admin/testing.js'
import { renderWithSession } from '../../test-utils.jsx'
import { setScope } from '../../scope/index.js'

afterEach(() => vi.unstubAllGlobals())

const ago = (hours) => new Date(Date.now() - hours * 3600000).toISOString()
const PROD = { backup_max_age_hours: 24, label: 'env:production' }
const ROWS = [
  { instance_id: 1, name: 'Production PKI', verdict: 'ok', code: 'backup_ok', params: { age_hours: 12, objective_hours: 24 }, scheduled: true, last_archive_at: ago(12), last_outcome: 'ok', objective: PROD },
  { instance_id: 4, name: 'Branch office', verdict: 'watch', code: 'backup_too_old', params: { age_hours: 46, objective_hours: 24 }, scheduled: true, last_archive_at: ago(46), last_outcome: 'ok', objective: PROD },
  { instance_id: 6, name: 'Client A, recovery site', verdict: 'action', code: 'backup_failed', params: {}, scheduled: true, last_archive_at: ago(216), last_outcome: 'failed', objective: PROD },
  { instance_id: 9, name: 'Lab cluster', verdict: 'action', code: 'backup_not_scheduled', params: {}, scheduled: false, last_archive_at: null, last_outcome: null, objective: { backup_max_age_hours: 168, label: null } },
  { instance_id: 10, name: 'Edge container', verdict: 'unread', code: 'not_read', params: { state: 'down' }, scheduled: null, last_archive_at: null, last_outcome: null, objective: { backup_max_age_hours: 168, label: null } },
]
// the tiles read these counts, not the rows: a count the page made itself would not match them
const COUNTS = {
  by_verdict: { ok: 4, watch: 1, action: 5, unread: 3 },
  by_code: { backup_ok: 4, backup_too_old: 1, backup_failed: 3, backup_not_scheduled: 2, not_read: 3 },
}

function server(rows = ROWS, counts = COUNTS) {
  return fakeApi((c) => {
    if (c.path === '/posture/backups') return ok({ backups: rows, ...counts })
    if (c.path === '/objectives') return ok({ default_hours: 168, objectives: [{ label: 'env:production', backup_max_age_hours: 24 }] })
    return null
  })
}

const rowOf = async (name) => (await screen.findByRole('link', { name })).closest('tr')
const tile = (label) => screen.getByText(label, { selector: '.tile .k' }).closest('.tile')

describe('Backups', () => {
  it('four tiles from the server counts', async () => {
    vi.stubGlobal('fetch', server().fetch)
    renderWithSession(<Backups />, { path: '/backups' })
    await rowOf('Production PKI')
    expect(within(tile('Within objective')).getByText('4').closest('.v')).toHaveTextContent('4 / 10')
    expect(tile('Within objective')).toHaveTextContent('env:production 24 h, other labels 7 d')
    expect(tile('Last run failed').querySelector('.v')).toHaveTextContent('3')
    expect(tile('Last run failed')).toHaveTextContent('The archive on disk is the previous one')
    expect(tile('Without a schedule').querySelector('.v')).toHaveTextContent('2')
    expect(tile('Without a schedule')).toHaveTextContent('Never backed up by itself')
    expect(tile('Not read').querySelector('.v')).toHaveTextContent('3')
    expect(tile('Not read')).toHaveAttribute('href', '/instances')
    expect(document.querySelectorAll('.tiles .tile')).toHaveLength(4)
  })

  it('names each instance with its address, as Instances does', async () => {
    vi.stubGlobal('fetch', server([{ ...ROWS[0], url: 'https://pki.example.com:8443' }], { by_verdict: { ok: 1, watch: 0, action: 0, unread: 0 }, by_code: { backup_ok: 1 } }).fetch)
    renderWithSession(<Backups />, { path: '/backups' })
    await rowOf('Production PKI')
    expect(screen.getByText('pki.example.com:8443')).toHaveClass('sub')
  })

  it('none failed and none unscheduled say so', async () => {
    vi.stubGlobal('fetch', server([ROWS[0]], { by_verdict: { ok: 1, watch: 0, action: 0, unread: 0 }, by_code: { backup_ok: 1 } }).fetch)
    renderWithSession(<Backups />, { path: '/backups' })
    await rowOf('Production PKI')
    expect(tile('Last run failed')).toHaveTextContent('None')
    expect(tile('Without a schedule')).toHaveTextContent('None')
    expect(tile('Within objective').querySelector('[data-verdict]')).toHaveAttribute('data-verdict', 'ok')
  })

  it('everything unread is not read, never none nor in order', async () => {
    vi.stubGlobal('fetch', server([ROWS[4]], { by_verdict: { ok: 0, watch: 0, action: 0, unread: 1 }, by_code: { not_read: 1 } }).fetch)
    renderWithSession(<Backups />, { path: '/backups' })
    await rowOf('Edge container')
    for (const name of ['Within objective', 'Last run failed', 'Without a schedule']) {
      expect(tile(name).querySelector('[data-verdict]'), name).toHaveAttribute('data-verdict', 'na')
      expect(tile(name).querySelector('.s'), name).toHaveTextContent('Not read')
      expect(tile(name), name).not.toHaveTextContent('None')
    }
  })

  it('in order but some unread is not read', async () => {
    vi.stubGlobal('fetch', server([ROWS[0], ROWS[4]], { by_verdict: { ok: 1, watch: 0, action: 0, unread: 1 }, by_code: { backup_ok: 1, not_read: 1 } }).fetch)
    renderWithSession(<Backups />, { path: '/backups' })
    await rowOf('Production PKI')
    expect(tile('Within objective').querySelector('[data-verdict]')).toHaveAttribute('data-verdict', 'na')
    expect(tile('Last run failed')).toHaveTextContent('Not read')
    expect(tile('Last run failed')).not.toHaveTextContent('None')
  })

  it('age bar carries the objective mark', async () => {
    vi.stubGlobal('fetch', server().fetch)
    renderWithSession(<Backups />, { path: '/backups' })
    const row = await rowOf('Production PKI')
    const bar = within(row).getByRole('img', { name: 'Age against objective: 12 h / 24 h' })
    // half the bar is the objective: 12 h of 24 h fills a quarter
    expect(bar.querySelector('i')).toHaveStyle({ width: '25%' })
    expect(bar.querySelector('i')).toHaveClass('ok')
    expect(bar.querySelector('u.mark')).toHaveAttribute('data-objective', '24')
    expect(within(row).getAllByRole('cell')[4]).toHaveTextContent('24 h')
    const late = within(await rowOf('Branch office')).getByRole('img', { name: 'Age against objective: 46 h / 24 h' })
    expect(late.querySelector('i')).toHaveClass('warn')
    expect(parseFloat(late.querySelector('i').style.width)).toBeCloseTo((46 / 48) * 100, 2)
    // a week's objective reads in days
    expect(within(await rowOf('Lab cluster')).getAllByRole('cell')[4]).toHaveTextContent('7 d')
  })

  it('no kept or off-host columns, no run button', async () => {
    vi.stubGlobal('fetch', server().fetch)
    renderWithSession(<Backups />, { path: '/backups' })
    await rowOf('Production PKI')
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Instance', 'Verdict', 'Newest archive', 'Age against objective', 'Objective', 'Last run'])
    expect(screen.queryByText(/Kept|Copy off the host|retention/)).toBeNull()
    expect(screen.queryByRole('button')).toBeNull()
    expect(screen.getByText(/The vertical mark is the objective/)).toBeInTheDocument()
  })

  it('not read row', async () => {
    vi.stubGlobal('fetch', server().fetch)
    renderWithSession(<Backups />, { path: '/backups' })
    const row = await rowOf('Edge container')
    const cells = within(row).getAllByRole('cell')
    expect(cells[1].querySelector('[data-verdict]')).toHaveAttribute('data-verdict', 'na')
    expect(cells[1]).toHaveTextContent('Not read')
    expect(cells[2]).toHaveTextContent('–')
    expect(within(cells[3]).queryByRole('img')).toBeNull()
    expect(cells[5]).toHaveTextContent('–')
    // verdict words of the other rows
    expect(within(await rowOf('Client A, recovery site')).getAllByRole('cell')[1]).toHaveTextContent('Failed')
    expect(within(await rowOf('Lab cluster')).getAllByRole('cell')[1]).toHaveTextContent('Not scheduled')
    expect(within(await rowOf('Branch office')).getAllByRole('cell')[1]).toHaveTextContent('Late')
    expect(within(await rowOf('Client A, recovery site')).getAllByRole('cell')[5]).toHaveTextContent('failed')
    expect(screen.getAllByRole('row')).toHaveLength(ROWS.length + 1)
  })

  it('reads the chosen scope', async () => {
    const api = server()
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Backups />, { path: '/backups' })
    await rowOf('Production PKI')
    setScope('client:a')
    await screen.findByText('Loading…')
    await rowOf('Production PKI')
    expect(api.calls.filter((c) => c.path === '/posture/backups').map((c) => c.query.scope)).toEqual([undefined, 'client:a'])
    setScope(null)
  })
})
