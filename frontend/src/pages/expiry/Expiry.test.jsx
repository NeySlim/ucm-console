import { fireEvent, screen, within } from '@testing-library/react'
import Expiry from './index.jsx'
import { EXPIRY_THRESHOLDS } from './urgency.js'
import { fakeApi, ok } from '../admin/testing.js'
import { renderWithSession } from '../../test-utils.jsx'

afterEach(() => vi.unstubAllGlobals())

const at = (days) => new Date(Date.now() + days * 86400000).toISOString()
const LINES = {
  30: [
    { instance_id: 7, name: 'Client B', kind: 'console_key', expires_at: at(9), days: 9, renewal: 'by_hand_on_the_instance' },
    { instance_id: 4, name: 'Branch office', kind: 'ca', expires_at: at(21), days: 21, renewal: 'on_the_instance', expiring_90_days: 1, expiring_365_days: 1, fresh: true },
  ],
  90: [
    { instance_id: 7, name: 'Client B', kind: 'console_key', expires_at: at(9), days: 9, renewal: 'by_hand_on_the_instance' },
    { instance_id: 4, name: 'Branch office', kind: 'ca', expires_at: at(21), days: 21, renewal: 'on_the_instance', expiring_90_days: 1, expiring_365_days: 1, fresh: true },
    { instance_id: 8, name: 'Staging', kind: 'tls_certificate', expires_at: at(34), days: 34, renewal: 'on_the_instance' },
  ],
}

function server(lines = LINES) {
  return fakeApi((c) => (c.path === '/posture/expiry' ? ok({ horizon: Number(c.query.horizon), expiries: lines[c.query.horizon] ?? [] }) : null))
}

const bodyRows = async () => {
  const table = await screen.findByRole('table', { name: 'What expires, soonest first' })
  return within(table).getAllByRole('row').slice(1).map((r) => within(r).getAllByRole('cell').map((c) => c.textContent.trim()))
}

describe('Expiry', () => {
  it('three MVP kinds, soonest first', async () => {
    const api = server()
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Expiry />, { path: '/expiry' })
    expect(await bodyRows()).toEqual([
      ['Console key', 'Console keys', 'Client B', 'in 9 d', 'by hand, on the instance'],
      ['Nearest authority expiry', 'Authorities', 'Branch office', 'in 21 d', 'on the instance'],
      ['Instance TLS certificate', 'Instance TLS', 'Staging', 'in 34 d', 'on the instance'],
    ])
    expect(api.calls[0].query).toEqual({ horizon: '90' })
    // the horizon: one row per kind, a mark per line that opens its instance and names it
    expect([...document.querySelectorAll('.hz-row .lab')].map((l) => l.textContent)).toEqual(['Authorities', 'Console keys', 'Instance TLS'])
    const mark = screen.getByRole('link', { name: 'Console key · Client B · in 9 d' })
    expect(mark).toHaveAttribute('href', '/instances/7')
    // the verdicts' thresholds: key within 14 days and TLS within 45 watched, CA within 90 an action
    expect(mark).toHaveClass('warn')
    expect(screen.getByRole('link', { name: 'Instance TLS certificate · Staging · in 34 d' })).toHaveClass('warn')
    expect(screen.getByRole('link', { name: 'Nearest authority expiry · Branch office · in 21 d' })).toHaveClass('bad')
    expect(screen.getByText('in 9 d')).toHaveClass('t-warn')
    expect(screen.getByText('in 21 d')).toHaveClass('t-bad')
    expect(screen.getByRole('link', { name: 'Client B' })).toHaveAttribute('href', '/instances/7')
    // under the legend, the thresholds of each kind
    expect(screen.getByText('Authorities: action within 90 days, attention within 365. Console keys: attention within 14 days. Instance TLS: attention within 45 days.')).toHaveClass('legend')
  })

  it('reads the thresholds from the shared constant', async () => {
    const before = EXPIRY_THRESHOLDS.console_key.warn
    EXPIRY_THRESHOLDS.console_key.warn = 7
    try {
      vi.stubGlobal('fetch', server().fetch)
      renderWithSession(<Expiry />, { path: '/expiry' })
      expect(await screen.findByText(/Console keys: attention within 7 days\./)).toBeInTheDocument()
    } finally {
      EXPIRY_THRESHOLDS.console_key.warn = before
    }
  })

  it('horizon filter', async () => {
    const api = server()
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Expiry />, { path: '/expiry' })
    expect(await bodyRows()).toHaveLength(3)
    expect(screen.getByRole('link', { name: '90 days' })).toHaveAttribute('aria-current', 'true')
    fireEvent.click(screen.getByRole('link', { name: '30 days' }))
    expect(await screen.findByRole('link', { name: '30 days', current: true })).toBeInTheDocument()
    expect(await bodyRows()).toHaveLength(2)
    expect(api.calls.map((c) => c.query.horizon)).toEqual(['90', '30'])
    expect(screen.queryByText('Staging')).toBeNull()
    expect(screen.getByRole('link', { name: /Expiry report/ })).toHaveAttribute('href', '/reports?kind=expiry_forecast')
  })

  it('no revocation kind, no issued-certificates card', async () => {
    vi.stubGlobal('fetch', server().fetch)
    renderWithSession(<Expiry />, { path: '/expiry' })
    await bodyRows()
    expect(screen.queryByText(/Revocation/)).toBeNull()
    expect(screen.queryByText(/CRL|OCSP/)).toBeNull()
    expect(screen.queryByText('Certificates issued, by instance')).toBeNull()
    expect(screen.queryByText(/MVP|P2/)).toBeNull()
    expect(screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual(['Horizon', 'What expires, soonest first'])
  })

  it('empty state', async () => {
    vi.stubGlobal('fetch', server({ 90: [] }).fetch)
    renderWithSession(<Expiry />, { path: '/expiry' })
    expect(await screen.findByText('Nothing expires within this horizon.')).toBeInTheDocument()
    expect(screen.queryByRole('table')).toBeNull()
  })

  it('a CA date not read again is marked not read', async () => {
    const stale = [{ ...LINES[90][1], fresh: false }]
    vi.stubGlobal('fetch', server({ 90: stale }).fetch)
    renderWithSession(<Expiry />, { path: '/expiry' })
    await bodyRows()
    expect(screen.getByRole('img', { name: 'Not read' })).toBeInTheDocument()
  })

  it('loading and error states', async () => {
    let fail = true
    const api = fakeApi(() => (fail ? [500, { error: { code: 'internal_error', message: 'x' } }] : ok({ horizon: 90, expiries: [] })))
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Expiry />, { path: '/expiry' })
    expect(screen.getByText('Loading…')).toBeInTheDocument()
    expect(await screen.findByRole('alert')).toHaveTextContent('The console did not answer.')
    fail = false
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('Nothing expires within this horizon.')).toBeInTheDocument()
  })
})
