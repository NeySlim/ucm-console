import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import List from './List.jsx'
import { renderWithSession, sessionOf } from '../../test-utils.jsx'
import { setScope } from '../../scope/index.js'
import { instance, ok, server, stateView } from './testing.js'

const FLEET = [
  instance(1, 'Production PKI', ['env:production', 'site:paris']),
  instance(2, 'Client A', ['env:production', 'client:a']),
  instance(3, 'Lab cluster', ['env:lab']),
  instance(4, 'Client A, recovery site', ['client:a', 'role:dr']),
  instance(5, 'Loose box', []),
]

function fleetRoutes(list = FLEET) {
  const routes = {
    'GET /instances': ok({ instances: list, total: list.length }),
    'GET /posture/overview': ok({ matrix: list.map((x) => ({ instance_id: x.id, worst: x.id === 2 ? 'action' : 'ok' })) }),
  }
  for (const x of list) routes[`GET /instances/${x.id}/state`] = ok(stateView(x.id === 2 ? 'tls_mismatch' : 'up'))
  return routes
}

function show(routes = fleetRoutes(), session = sessionOf('console_admin'), path = '/instances') {
  const fetch = server(routes)
  vi.stubGlobal('fetch', fetch)
  renderWithSession(<List />, { session, path })
  return fetch
}

// the group lines of the table, in order, and the instances under each
function groups() {
  const out = []
  for (const tr of document.querySelectorAll('tbody tr')) {
    if (tr.classList.contains('grp')) out.push([tr.textContent, []])
    else out.at(-1)?.[1].push(tr.querySelector('[data-instance]').dataset.instance)
  }
  return out
}

afterEach(() => vi.unstubAllGlobals())

describe('List', () => {
  it('groups by environment, by client and flat', async () => {
    show()
    expect(await screen.findByRole('heading', { level: 2, name: '5 instances' })).toBeInTheDocument()
    expect(groups()).toEqual([
      ['Production · 2', ['Production PKI', 'Client A']],
      ['Lab · 1', ['Lab cluster']],
      ['Other · 2', ['Client A, recovery site', 'Loose box']],
    ])
    // grouped by environment, the env label is the group: the labels column keeps the others
    expect(screen.getAllByText('site:paris')).toHaveLength(1)
    expect(screen.queryByText('env:production')).toBeNull()

    fireEvent.click(screen.getByRole('link', { name: 'By client' }))
    await waitFor(() => expect(groups()[0][0]).toBe('client:a · 2'))
    expect(groups()).toEqual([
      ['client:a · 2', ['Client A', 'Client A, recovery site']],
      ['Other · 3', ['Production PKI', 'Lab cluster', 'Loose box']],
    ])
    expect(screen.getByRole('link', { name: 'By client' })).toHaveAttribute('aria-current', 'true')

    fireEvent.click(screen.getByRole('link', { name: 'Flat' }))
    await waitFor(() => expect(document.querySelectorAll('tbody tr.grp')).toHaveLength(0))
    expect([...document.querySelectorAll('[data-instance]')].map((a) => a.dataset.instance)).toEqual(FLEET.map((x) => x.name))
    expect(screen.getAllByText('env:production')).toHaveLength(2)
  })

  it('marks a version kept from an earlier answer', async () => {
    show()
    await screen.findByRole('heading', { level: 2, name: '5 instances' })
    const cell = (name) => screen.getByText(name, { selector: '[data-instance]' }).closest('tr').querySelector('[data-version]')
    // Client A presents another certificate: its version is the last one read, never a fresh one
    expect(cell('Client A')).toHaveAttribute('data-kept')
    expect(cell('Client A')).toHaveTextContent('3.5Kept from an earlier poll: not read at the last one')
    expect(cell('Production PKI')).not.toHaveAttribute('data-kept')
    expect(cell('Production PKI')).toHaveTextContent(/^3\.5$/)
  })

  it('marks a version as kept only when an earlier reading exists', async () => {
    const routes = fleetRoutes()
    // pending, never read; down without any answer kept; state request failed: the version is the enrolment's
    routes['GET /instances/3/state'] = ok(stateView('pending', { data: null, last_answer_at: null, fresh: false }))
    routes['GET /instances/4/state'] = ok(stateView('down', { data: null, last_answer_at: null }))
    routes['GET /instances/5/state'] = [500, { error: { code: 'internal', message: 'Failed.' } }]
    show(routes)
    await screen.findByRole('heading', { level: 2, name: '5 instances' })
    const cell = (name) => screen.getByText(name, { selector: '[data-instance]' }).closest('tr').querySelector('[data-version]')
    for (const name of ['Lab cluster', 'Client A, recovery site', 'Loose box']) {
      expect(cell(name)).toHaveTextContent(/^3\.5$/)
      expect(cell(name)).not.toHaveAttribute('data-kept')
    }
    expect(cell('Client A')).toHaveAttribute('data-kept')
  })

  it('marks the enrolment version when a fresh answer names no version', async () => {
    const routes = fleetRoutes()
    routes['GET /instances/3/state'] = ok(stateView('up', { data: { mode: 'single' }, fresh: true }))
    show(routes)
    await screen.findByRole('heading', { level: 2, name: '5 instances' })
    const cell = (name) => screen.getByText(name, { selector: '[data-instance]' }).closest('tr').querySelector('[data-version]')
    expect(cell('Lab cluster')).toHaveAttribute('data-kept')
    expect(cell('Production PKI')).not.toHaveAttribute('data-kept')
  })

  it('puts unlabelled instances under Other', async () => {
    show()
    await screen.findByText('Other · 2')
    const rows = [...document.querySelectorAll('tbody tr')]
    const other = rows.findIndex((r) => r.textContent === 'Other · 2')
    expect(other).toBe(rows.length - 3)
    expect(within(rows.at(-1)).getByText('Loose box')).toHaveAttribute('href', '/instances/5')
    // one row per instance: its state, mode, package, database, worst posture and the age of its read
    const row = screen.getByText('Client A').closest('tr')
    expect(within(row).getByText('Certificate changed')).toBeInTheDocument()
    expect(within(row).getByText('Single node')).toBeInTheDocument()
    expect(within(row).getByText('DEB')).toBeInTheDocument()
    expect(within(row).getByText('PostgreSQL 16.4')).toBeInTheDocument()
    expect(within(row).getByRole('img', { name: 'Action required' }).parentElement).toHaveAttribute('title', 'Worst of the six posture dimensions')
    expect(within(row).getByText(/^26 min$/)).toHaveClass('t-bad')
    expect(within(screen.getByText('Lab cluster').closest('tr')).getByText(/^1\d s$/)).toHaveClass('muted')
  })

  it('export and add follow the role', async () => {
    show()
    await screen.findByText('Production PKI')
    expect(screen.getByRole('link', { name: 'Export' })).toHaveAttribute('href', '/api/v1/instances/export.csv')
    expect(screen.getByRole('link', { name: 'Add an instance' })).toHaveAttribute('href', '/instances/add')
    vi.unstubAllGlobals()
    document.body.innerHTML = ''

    const fetch = show(fleetRoutes(), sessionOf('fleet_viewer', { wholeFleet: true }))
    await screen.findByText('Production PKI')
    expect(screen.getByRole('link', { name: 'Export' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Add an instance' })).toBeNull()
    // a label chosen in the scope narrows the export and every read of the list
    act(() => setScope('client:a'))
    await waitFor(() => expect(screen.getByRole('link', { name: 'Export' })).toHaveAttribute('href', '/api/v1/instances/export.csv?scope=client%3Aa'))
    await waitFor(() => expect(fetch.calls.some((c) => c.path === '/instances' && c.query.scope === 'client:a')).toBe(true))
  })

  it('empty, no-match, loading and error states', async () => {
    let answer = [500, { error: { code: 'internal', message: 'Boom.' } }]
    const routes = { 'GET /instances': () => answer }
    show(routes)
    expect(screen.getByText('Loading the fleet…')).toBeInTheDocument()
    expect(await screen.findByText('The fleet could not be read')).toBeInTheDocument()
    expect(screen.getByText('The console answered 500 to GET /api/v1/instances.')).toBeInTheDocument()

    answer = ok({ instances: [], total: 0 })
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No instance yet')).toBeInTheDocument()
    expect(screen.getByText('Create an API key on a UCM instance with read:instance alone, or with the Instance management (fleet console) preset if the console starts backups and updates, then add it here.')).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: 'Add an instance' })).toHaveLength(2)

    // a viewer is told to ask for a wider scope, with nothing to click
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
    show(routes, sessionOf('fleet_viewer', { wholeFleet: false, labels: [{ name: 'client:z', instances: 0 }] }))
    expect(await screen.findByText('No instance in your scope')).toBeInTheDocument()
    expect(screen.getByText('Ask a console administrator to widen your scope.')).toBeInTheDocument()
    expect(screen.queryByRole('button')).toBeNull()

    // a label chosen from the whole fleet that holds nothing: reset the filter
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
    const fetch = show({ 'GET /instances': (call) => (call.query.scope ? ok({ instances: [], total: 0 }) : ok({ instances: [FLEET[0]], total: 1 })), 'GET /instances/1/state': ok(stateView()) })
    act(() => setScope('client:a'))
    expect(await screen.findByText('No instance matches')).toBeInTheDocument()
    expect(screen.getByText('Change the search or the filters.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Reset the filters' }))
    expect(await screen.findByText('Production PKI')).toBeInTheDocument()
    expect(fetch.calls.filter((c) => c.path === '/instances').at(-1).query.scope).toBeUndefined()

    // a label chosen from a scope of two labels: the reset goes back to the whole scope
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
    const two = sessionOf('fleet_viewer', { wholeFleet: false, labels: [{ name: 'client:a', instances: 0 }, { name: 'client:b', instances: 1 }] })
    const again = show({ 'GET /instances': (call) => (call.query.scope ? ok({ instances: [], total: 0 }) : ok({ instances: [FLEET[0]], total: 1 })), 'GET /instances/1/state': ok(stateView()) }, two)
    act(() => setScope('client:a'))
    expect(await screen.findByText('No instance matches')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Reset the filters' }))
    expect(await screen.findByText('Production PKI')).toBeInTheDocument()
    expect(again.calls.filter((c) => c.path === '/instances').at(-1).query.scope).toBeUndefined()
  })
})
