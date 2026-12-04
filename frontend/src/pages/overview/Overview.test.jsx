import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { setScope } from '../../scope/index.js'
import { CollectorContext } from '../../shell/collector.jsx'
import { fakeFetch, renderWithSession, sessionOf } from '../../test-utils.jsx'
import Overview from './index.jsx'
import { EMPTY, EXPIRIES, OVERVIEW, SCOPED } from './testing.js'

afterEach(() => vi.unstubAllGlobals())

const answered = (overview = OVERVIEW) => ({
  '/posture/overview': [200, { data: overview }],
  '/posture/expiry': [200, { data: { horizon: 365, expiries: EXPIRIES } }],
})

function show(session = sessionOf('console_admin'), collector = { instances: { answering: 8, total: 12 } }) {
  return renderWithSession(
    <CollectorContext.Provider value={collector}>
      <Overview />
    </CollectorContext.Provider>,
    { session },
  )
}

describe('Overview', () => {
  it('an empty queue over unread instances is not read', async () => {
    const pending = { ...OVERVIEW, queue: [], tiles: { ...OVERVIEW.tiles, by_dimension: { ...OVERVIEW.tiles.by_dimension, expiry: { ok: 0, watch: 0, action: 0, unread: 12 } } } }
    vi.stubGlobal('fetch', fakeFetch(answered(pending)))
    show()
    const queue = await screen.findByRole('region', { name: 'To handle' })
    expect(within(queue).getByText('Not read', { selector: '.w' })).toBeInTheDocument()
    expect(within(queue).queryByText('Nothing to handle in this scope')).toBeNull()
  })

  it('loading, error and empty fleet states', async () => {
    // loading: no answer yet
    vi.stubGlobal('fetch', () => new Promise(() => {}))
    const first = show()
    expect(screen.getByRole('heading', { level: 1, name: 'Fleet posture' })).toBeInTheDocument()
    expect(screen.getByText('Loading the fleet…')).toBeInTheDocument()
    first.unmount()

    // error, then Retry reads again
    let fail = true
    const ok = fakeFetch(answered())
    const failing = fakeFetch({ '/posture/overview': [500, { error: { code: 'internal', message: 'Boom.' } }] })
    vi.stubGlobal('fetch', (...args) => (fail ? failing(...args) : ok(...args)))
    const second = show()
    const alert = await screen.findByRole('alert')
    expect(within(alert).getByText('The fleet could not be read')).toBeInTheDocument()
    expect(within(alert).getByText('The console answered 500 to GET /api/v1/posture/overview.')).toBeInTheDocument()
    fail = false
    fireEvent.click(within(alert).getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('Instances answering')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).toBeNull()
    second.unmount()

    // empty fleet: the way to add an instance for an administrator, the viewer's sentence otherwise
    vi.stubGlobal('fetch', fakeFetch(answered(EMPTY)))
    const third = show()
    expect(await screen.findByText('No instance yet')).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: 'Add an instance' }).length).toBeGreaterThan(0)
    expect(screen.getByText('Create an API key on a UCM instance with read:instance alone, or with the Instance management (fleet console) preset if the console starts backups and updates, then add it here.')).toBeInTheDocument()
    expect(document.querySelector('.tiles')).toBeNull()
    third.unmount()
    show(sessionOf('fleet_viewer'))
    expect(await screen.findByText('No instance in your scope')).toBeInTheDocument()
    expect(screen.getByText('Ask a console administrator to widen your scope.')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Add an instance' })).toBeNull()
  })

  it('add an instance only for a console admin', async () => {
    vi.stubGlobal('fetch', fakeFetch(answered()))
    const admin = show()
    await screen.findByText('Instances answering')
    expect(screen.getByRole('link', { name: 'Add an instance' })).toHaveAttribute('href', '/instances/add')
    expect(screen.getByRole('link', { name: 'Posture report' })).toHaveAttribute('href', '/reports?kind=fleet_posture')
    admin.unmount()
    for (const role of ['fleet_operator', 'fleet_viewer']) {
      const other = show(sessionOf(role))
      await screen.findByText('Instances answering')
      expect(screen.queryByRole('link', { name: 'Add an instance' })).toBeNull()
      expect(screen.getByRole('link', { name: 'Posture report' })).toBeInTheDocument()
      other.unmount()
    }
  })

  it('reads every figure again for the chosen scope', async () => {
    const fetch = fakeFetch(answered())
    vi.stubGlobal('fetch', async (url, init) => {
      const scoped = String(url).includes('scope=client%3Aa')
      if (scoped && String(url).includes('/posture/overview')) return new Response(JSON.stringify({ data: SCOPED }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      return fetch(url, init)
    })
    show()
    await screen.findByText('Instances answering')
    expect(screen.getAllByRole('row').filter((r) => r.querySelector('a.nm'))).toHaveLength(12)
    act(() => setScope('client:a'))
    await waitFor(() => expect(screen.getAllByRole('row').filter((r) => r.querySelector('a.nm'))).toHaveLength(2))
    expect(fetch.calls.some((c) => c.url.includes('/posture/expiry') && c.url.includes('scope=client%3Aa'))).toBe(true)
    expect(screen.queryByRole('link', { name: 'Production PKI' })).toBeNull()
    expect(document.querySelectorAll('.queue li[data-cause]')).toHaveLength(SCOPED.queue.length)
  })
})
