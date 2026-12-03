import { createElement } from 'react'
import { act, screen, waitFor } from '@testing-library/react'
import { AlertsCount, refreshAlertsCount } from './alertsCount.js'
import { counterFor } from './counters.js'
import { setScope } from '../scope/index.js'
import { fakeApi, ok, refuse } from '../pages/admin/testing.js'
import { renderWithSession, sessionOf } from '../test-utils.jsx'

afterEach(() => vi.unstubAllGlobals())

// the server's count of the open alerts, by the scope asked
function server(totals) {
  return fakeApi((c) => (c.path === '/alerts/count' ? ok({ total: totals[c.query.scope ?? ''] ?? 0, by_severity: {} }) : null))
}

describe('alertsCount', () => {
  it('count follows the scope', async () => {
    const api = server({ '': 4, 'client:a': 1 })
    vi.stubGlobal('fetch', api.fetch)
    expect(counterFor('alerts')).toBe(AlertsCount)
    renderWithSession(createElement(AlertsCount), { session: sessionOf('fleet_operator') })
    // the badge counts the alerts not acknowledged: its tooltip and its name say so
    const badge = await screen.findByText('4')
    expect(badge).toHaveAttribute('title', '4 alerts not acknowledged')
    expect(badge).toHaveAttribute('aria-label', '4 alerts not acknowledged')
    expect(api.calls[0].query).toEqual({})
    await act(async () => {
      setScope('client:a')
    })
    expect(await screen.findByText('1')).toHaveClass('cnt')
    expect(screen.getByText('1')).toHaveAttribute('aria-label', '1 alert not acknowledged')
    expect(screen.queryByText('4')).toBeNull()
    expect(api.calls.at(-1).query).toEqual({ scope: 'client:a' })
    await act(async () => {
      setScope(null)
    })
    expect(await screen.findByText('4')).toBeInTheDocument()
  })

  it('no badge at zero', async () => {
    const totals = { '': 0 }
    const api = server(totals)
    vi.stubGlobal('fetch', api.fetch)
    const { container } = renderWithSession(createElement(AlertsCount), { session: sessionOf('fleet_viewer') })
    await waitFor(() => expect(api.calls).toHaveLength(1))
    expect(container).toBeEmptyDOMElement()
    // read again with the page: an alert opened since shows
    totals[''] = 2
    await act(async () => refreshAlertsCount())
    expect(await screen.findByText('2')).toHaveClass('cnt')
    totals[''] = 0
    await act(async () => refreshAlertsCount())
    await waitFor(() => expect(container).toBeEmptyDOMElement())
  })

  it('a count not read shows a neutral question mark, never zero', async () => {
    const state = { fail: true, total: 3 }
    vi.stubGlobal('fetch', fakeApi((c) => (c.path === '/alerts/count' ? (state.fail ? refuse(500, 'internal') : ok({ total: state.total, by_severity: {} })) : null)).fetch)
    const { container } = renderWithSession(createElement(AlertsCount), { session: sessionOf('fleet_viewer') })
    const unread = await screen.findByText('?')
    expect(unread).toHaveClass('cnt')
    expect(unread).toHaveAttribute('title', 'Alert count not read')
    expect(unread).toHaveAttribute('aria-label', 'Alert count not read')
    state.fail = false
    await act(async () => refreshAlertsCount())
    expect(await screen.findByText('3')).toHaveAttribute('aria-label', '3 alerts not acknowledged')
    // a count read then lost: the last read failed, the badge says so
    state.fail = true
    await act(async () => refreshAlertsCount())
    expect(await screen.findByText('?')).toBeInTheDocument()
    expect(screen.queryByText('3')).toBeNull()
    // zero read: no badge
    state.fail = false
    state.total = 0
    await act(async () => refreshAlertsCount())
    await waitFor(() => expect(container).toBeEmptyDOMElement())
  })
})
