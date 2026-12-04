import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import Alerts from './index.jsx'
import { fakeApi, ok, refuse } from '../admin/testing.js'
import { renderWithSession, sessionOf } from '../../test-utils.jsx'
import i18n from '../../i18n/index.js'

afterEach(() => vi.unstubAllGlobals())

const ago = (minutes) => new Date(Date.now() - minutes * 60000).toISOString().replace(/\.\d+Z$/, '+00:00')
const alert = (over) => ({
  id: 1, instance_id: 5, name: 'Client A', dimension: 'link', nature: 'link_tls_mismatch', severity: 'action',
  severity_changed_at: null, state: 'open', opened_at: ago(120), acknowledged_by: null, acknowledged_by_name: null,
  acknowledged_at: null, closed_at: null, concordant_reads: 3, ...over,
})
const TLS = alert({})
const BACKUP = alert({ id: 2, instance_id: 6, name: 'Client A, recovery site', dimension: 'backup', nature: 'backup_failed', opened_at: ago(8 * 1440), state: 'acknowledged', acknowledged_by: 3, acknowledged_by_name: 'L. Okafor', acknowledged_at: ago(60) })
const KEY = alert({ id: 3, instance_id: 7, name: 'Client B', dimension: 'link', nature: 'key_expires_soon', severity: 'watch', opened_at: ago(5 * 1440) })
const CLOSED = alert({ id: 4, instance_id: 8, name: 'Staging', dimension: 'availability', nature: 'maintenance', severity: 'watch', state: 'closed', opened_at: ago(2 * 1440), closed_at: ago(1440) })
const QUEUE = [{ instance_id: 7, name: 'Client B', dimension: 'link', nature: 'key_expires_soon', verdict: 'watch', params: { days: 9 }, since: ago(5 * 1440) }]

/** The server of B9: live alerts on `open`, plus the closed ones on `all`; acknowledging turns an open alert. */
function server({ alerts = [TLS, BACKUP, KEY, CLOSED], queue = QUEUE, me = 'Fleet Operator' } = {}) {
  const held = alerts.map((a) => ({ ...a }))
  return fakeApi((c) => {
    if (c.path === '/alerts' && c.method === 'GET') return ok({ alerts: held.filter((a) => c.query.state === 'all' || a.state !== 'closed') })
    if (c.path === '/posture/overview') return ok({ queue })
    if (c.path === '/alerts/count') return ok({ total: held.filter((a) => a.state === 'open').length, by_severity: {} })
    const ack = /^\/alerts\/(\d+)\/acknowledge$/.exec(c.path)
    if (ack && c.method === 'POST') {
      const found = held.find((a) => a.id === Number(ack[1]))
      if (found.state === 'closed') return refuse(409, 'alert_closed')
      Object.assign(found, { state: 'acknowledged', acknowledged_by: 9, acknowledged_by_name: me, acknowledged_at: ago(0) })
      return ok({ ...found })
    }
    return null
  })
}

const rows = async () => {
  const table = await screen.findByRole('table', { name: 'Alerts' })
  return within(table).getAllByRole('row').slice(1)
}
const texts = async () => (await rows()).map((r) => within(r).getAllByRole('cell').map((c) => c.textContent.trim()))
const rowOf = async (title) => (await rows()).find((r) => r.textContent.includes(title))

describe('Alerts', () => {
  it('open and thirty-day filters', async () => {
    const api = server()
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Alerts />, { path: '/alerts', session: sessionOf('fleet_viewer') })
    expect(screen.getByRole('heading', { level: 1, name: 'Alerts' })).toBeInTheDocument()
    expect(screen.getByText('One alert per cause, closed by itself when the instance says the cause is gone.')).toBeInTheDocument()
    expect(await texts()).toEqual([
      ['TLS certificate changed', 'Client A', '2 h ago', 'Open', '–', ''],
      ['The last scheduled backup failed', 'Client A, recovery site', '8 d ago', 'Acknowledged', 'L. Okafor', ''],
      ['Console key expires in 9 days', 'Client B', '5 d ago', 'Open', '–', ''],
    ].map((r) => r.map((c) => expect.stringContaining(c))))
    expect(api.calls.find((c) => c.path === '/alerts').query).toEqual({ state: 'open' })
    const open = screen.getByRole('link', { name: 'Open · 3' })
    expect(open).toHaveAttribute('aria-current', 'true')
    fireEvent.click(screen.getByRole('link', { name: 'All, 30 days' }))
    expect(await screen.findByRole('link', { name: 'All, 30 days', current: true })).toBeInTheDocument()
    await waitFor(async () => expect(await rows()).toHaveLength(4))
    expect(api.calls.filter((c) => c.path === '/alerts').map((c) => c.query)).toEqual([{ state: 'open' }, { state: 'all', days: '30' }])
    const closed = await rowOf('Cause gone: Maintenance in progress')
    expect(within(closed).getAllByRole('cell')[0]).toHaveTextContent(/^Cause gone: Maintenance in progress$/)
    expect(within(closed).getByText('Closed by itself', { selector: '[data-state]' })).toBeInTheDocument()
    // the open count is the live alerts of the list, whatever the filter
    expect(screen.getByRole('link', { name: 'Open · 3' })).toBeInTheDocument()
    expect(within(closed).getByRole('link', { name: 'Staging' })).toHaveAttribute('href', '/instances/8')
  })

  it('acknowledge only for an operator', async () => {
    for (const [role, buttons] of [['fleet_viewer', 0], ['fleet_operator', 2], ['console_admin', 2]]) {
      vi.stubGlobal('fetch', server().fetch)
      const { unmount } = renderWithSession(<Alerts />, { path: '/alerts', session: sessionOf(role) })
      await rows()
      expect(screen.queryAllByRole('button', { name: 'Acknowledge' }), role).toHaveLength(buttons)
      if (buttons) {
        // on an open alert only: never on one already acknowledged
        expect(within(await rowOf('The last scheduled backup failed')).queryByRole('button')).toBeNull()
        expect(within(await rowOf('TLS certificate changed')).getByRole('button', { name: 'Acknowledge' })).toBeEnabled()
      }
      unmount()
    }
  })

  it('acknowledged alert stays listed with who took it', async () => {
    const api = server()
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Alerts />, { path: '/alerts', session: sessionOf('fleet_operator') })
    fireEvent.click(within(await rowOf('TLS certificate changed')).getByRole('button', { name: 'Acknowledge' }))
    await waitFor(() => expect(api.writes().map((c) => [c.method, c.path])).toEqual([['POST', '/alerts/1/acknowledge']]))
    expect(api.writes()[0].headers['X-CSRF-Token']).toBe('csrf-test-token')
    await waitFor(async () => expect(within(await rowOf('TLS certificate changed')).queryByRole('button')).toBeNull())
    const row = await rowOf('TLS certificate changed')
    expect(within(row).getByText('Acknowledged')).toBeInTheDocument()
    expect(within(row).getByText('Fleet Operator')).toBeInTheDocument()
    // still in the open list, read again: three live alerts
    await waitFor(() => expect(api.calls.filter((c) => c.path === '/alerts')).toHaveLength(2))
    expect(await rows()).toHaveLength(3)
    expect(screen.getByRole('link', { name: 'Open · 3' })).toHaveAttribute('aria-current', 'true')
  })

  it('a closed alert cannot be acknowledged and says why', async () => {
    vi.stubGlobal('fetch', server().fetch)
    renderWithSession(<Alerts />, { path: '/alerts', session: sessionOf('fleet_operator') })
    const row = await rowOf('TLS certificate changed')
    // the cause went between the read and the click
    vi.stubGlobal('fetch', fakeApi((c) => (c.method === 'POST' ? refuse(409, 'alert_closed') : c.path === '/alerts' ? ok({ alerts: [BACKUP, KEY] }) : c.path === '/posture/overview' ? ok({ queue: QUEUE }) : null)).fetch)
    fireEvent.click(within(row).getByRole('button', { name: 'Acknowledge' }))
    expect(await screen.findByText('This alert closed by itself in the meantime.')).toBeInTheDocument()
    await waitFor(async () => expect(await rows()).toHaveLength(2))
  })

  it('no who-is-told card, no silenced state', async () => {
    vi.stubGlobal('fetch', server().fetch)
    const { container } = renderWithSession(<Alerts />, { path: '/alerts?state=all', session: sessionOf('console_admin') })
    await rows()
    expect(screen.getAllByRole('heading').map((h) => h.textContent)).toEqual(['Alerts', 'Alerts'])
    expect(container.textContent).not.toMatch(/Who is told|Silenced|silence|digest|feed|sending|Any change/i)
    expect(screen.queryByRole('columnheader', { name: /Label|When|^To$/ })).toBeNull()
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Alert', 'Instance', 'Since', 'State', 'By', 'Action'])
    expect(screen.getByText('An alert carries the instance, the state and the time. Never a log line, a subject or anything an instance answered.')).toBeInTheDocument()
  })

  it('empty state', async () => {
    vi.stubGlobal('fetch', server({ alerts: [CLOSED] }).fetch)
    renderWithSession(<Alerts />, { path: '/alerts', session: sessionOf('fleet_viewer') })
    expect(await screen.findByText('No open alert')).toBeInTheDocument()
    expect(screen.queryByRole('table')).toBeNull()
    expect(screen.getByRole('link', { name: 'Open · 0' })).toBeInTheDocument()
    // nothing open is not a verdict: no "In order", no check
    expect(document.querySelector('[data-glyph="check"]')).toBeNull()
    expect(screen.queryByText(/In order/)).toBeNull()
  })

  it('loading, then an error that offers to try again', async () => {
    let fail = true
    vi.stubGlobal('fetch', fakeApi((c) => (c.path === '/alerts' ? (fail ? refuse(500, 'error') : ok({ alerts: [TLS] })) : ok({ queue: [] }))).fetch)
    renderWithSession(<Alerts />, { path: '/alerts', session: sessionOf('fleet_viewer') })
    expect(screen.getByText('Loading…')).toBeInTheDocument()
    expect(await screen.findByText('The alerts could not be read.')).toBeInTheDocument()
    fail = false
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await rows()).toHaveLength(1)
  })

  it('each alert shows the glyph and phrase of its severity', async () => {
    vi.stubGlobal('fetch', server().fetch)
    renderWithSession(<Alerts />, { path: '/alerts?state=all', session: sessionOf('fleet_viewer') })
    const mark = async (title) => within(await rowOf(title)).getByRole('img')
    const action = await mark('TLS certificate changed')
    expect(action).toHaveAccessibleName('Action required')
    expect(action.querySelector('[data-glyph]')).toHaveAttribute('data-glyph', 'x')
    const watch = await mark('Console key expires in 9 days')
    expect(watch).toHaveAccessibleName('Needs attention')
    expect(watch.querySelector('[data-glyph]')).toHaveAttribute('data-glyph', 'alert')
    // a closed alert: the check of the mockup, its state for a name
    const closed = await mark('Cause gone: Maintenance in progress')
    expect(closed).toHaveAccessibleName('Closed by itself')
    expect(closed.querySelector('[data-glyph]')).toHaveAttribute('data-glyph', 'check')
    expect(document.querySelectorAll('[data-glyph="check"]')).toHaveLength(1)
  })

  it('sorted by verdict, then by date: action first, closed last', async () => {
    // the server's order is the opening date, newest first: a newer watch and closed alert above an older action
    const newer = alert({ id: 5, instance_id: 7, name: 'Client B', dimension: 'link', nature: 'key_expires_soon', severity: 'watch', opened_at: ago(10) })
    const gone = alert({ id: 6, instance_id: 8, name: 'Staging', dimension: 'availability', nature: 'maintenance', severity: 'action', state: 'closed', opened_at: ago(5), closed_at: ago(1) })
    const older = alert({ id: 7, opened_at: ago(3 * 1440) })
    vi.stubGlobal('fetch', server({ alerts: [gone, newer, KEY, older] }).fetch)
    renderWithSession(<Alerts />, { path: '/alerts?state=all', session: sessionOf('fleet_viewer') })
    await rows()
    expect([...document.querySelectorAll('[data-alert]')].map((e) => Number(e.dataset.alert))).toEqual([7, 5, 3, 6])
  })

  it('French says « fermée d’elle-même » in the header as in the state', async () => {
    await i18n.changeLanguage('fr')
    try {
      vi.stubGlobal('fetch', server().fetch)
      renderWithSession(<Alerts />, { path: '/alerts?state=all', session: sessionOf('fleet_viewer') })
      await screen.findByText('Fermée d’elle-même')
      expect(document.body.textContent).toContain('fermée d’elle-même quand')
      expect(document.body.textContent).not.toMatch(/close d’elle-même/)
    } finally {
      await i18n.changeLanguage('en')
    }
  })

  it('titles a cause whose parameters are gone by its dimension and severity', async () => {
    const gone = alert({ id: 9, nature: 'key_expires_soon', severity: 'watch', state: 'closed', closed_at: ago(30) })
    vi.stubGlobal('fetch', server({ alerts: [gone], queue: QUEUE }).fetch)
    renderWithSession(<Alerts />, { path: '/alerts?state=all', session: sessionOf('fleet_viewer') })
    expect((await texts())[0][0]).toBe('Cause gone: Console link: Needs attention')
  })

  it('says when titles are shortened because the queue could not be read', async () => {
    const SHORT = 'Some titles are shortened: the queue “To handle” could not be read.'
    const answer = (queueFails, alerts) => fakeApi((c) => {
      if (c.path === '/alerts') return ok({ alerts })
      if (c.path === '/posture/overview') return queueFails ? refuse(500, 'internal') : ok({ queue: QUEUE })
      return null
    }).fetch
    // the queue unread and a live alert with parameters: titled by its dimension, and the line says why
    vi.stubGlobal('fetch', answer(true, [TLS, KEY]))
    const first = renderWithSession(<Alerts />, { path: '/alerts', session: sessionOf('fleet_viewer') })
    expect(await screen.findByRole('status')).toHaveTextContent(SHORT)
    expect((await texts()).map((r) => r[0])).toEqual(['TLS certificate changed', 'Console link: Needs attention'])
    first.unmount()
    // the queue unread, no title shortened: nothing to say
    vi.stubGlobal('fetch', answer(true, [TLS]))
    const second = renderWithSession(<Alerts />, { path: '/alerts', session: sessionOf('fleet_viewer') })
    await rows()
    expect(screen.queryByText(SHORT)).toBeNull()
    second.unmount()
    // the queue read: the full title, nothing to say
    vi.stubGlobal('fetch', answer(false, [TLS, KEY]))
    renderWithSession(<Alerts />, { path: '/alerts', session: sessionOf('fleet_viewer') })
    expect(await screen.findByText('Console key expires in 9 days')).toBeInTheDocument()
    expect(screen.queryByText(SHORT)).toBeNull()
  })
})
