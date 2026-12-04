import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import Instances from './index.jsx'
import { setCsrfToken } from '../../api/client.js'
import { ToastProvider } from '../../components/Toast.jsx'
import { SessionContext, adoptSession } from '../../shell/session.jsx'
import { sessionOf } from '../../test-utils.jsx'
import { answer, finding, instance, iso, ok, postureOf, server, stateView } from './testing.js'

const EDGE = instance(10, 'Edge container', ['env:edge', 'site:remote'], { url: 'https://edge.example.net:8443', version: '3.3' })
const CLA = instance(5, 'Client A', ['env:production', 'client:a'])

function routesFor(x, state, extra = {}) {
  return {
    [`GET /instances/${x.id}`]: ok(x),
    [`GET /instances/${x.id}/state`]: ok(state),
    [`GET /instances/${x.id}/history`]: ok({ retention_days: 30, transitions: [] }),
    [`GET /posture/instances/${x.id}`]: ok(postureOf(x.id)),
    ...extra,
  }
}

function show(path, routes, role = 'console_admin') {
  const fetch = server(routes)
  vi.stubGlobal('fetch', fetch)
  const session = sessionOf(role)
  adoptSession(session)
  setCsrfToken('csrf')
  render(
    <MemoryRouter initialEntries={[path]}>
      <SessionContext.Provider value={session}>
        <ToastProvider>
          <Routes>
            <Route path="/instances/*" element={<Instances />} />
          </Routes>
        </ToastProvider>
      </SessionContext.Provider>
    </MemoryRouter>,
  )
  return fetch
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('Detail', () => {
  it('kept values banner when unreachable', async () => {
    const down = stateView('down', { last_answer_at: iso(26 * 60), data: answer({ version: '3.3', install: { family: 'container' } }) })
    show('/instances/10', routesFor(EDGE, down))
    expect(await screen.findByRole('heading', { level: 1, name: /Edge container/ })).toBeInTheDocument()
    const banner = document.querySelector('[data-banner="kept"]')
    expect(banner).toHaveTextContent('The values below (version, mode, nodes) are the last ones read, 26 min ago. No verdict rests on them: what depends on them reads “Not read”.')
    // the values of the last answer are still shown, under that banner
    const identity = screen.getByRole('heading', { name: 'Identity' }).closest('section')
    expect(within(identity).getByText(/3\.3/)).toBeInTheDocument()
    expect(within(identity).getByText('Container')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Unreachable')
    expect(screen.getByText('https://edge.example.net:8443')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open its interface' })).toHaveAttribute('rel', 'noopener noreferrer')
    expect(screen.getByRole('link', { name: 'Open its interface' })).toHaveAttribute('target', '_blank')
  })

  it('certificate-changed banner opens the review', async () => {
    const changed = stateView('tls_mismatch', { last_answer_at: iso(2 * 3600), suspended: true })
    show('/instances/5', routesFor(CLA, changed, {
      'POST /instances/probe': ok({ url: CLA.url, certificate: { fingerprint: 'c0ffee00'.repeat(8), public_key_sha256: 'b0'.repeat(32), subject: 'CN=x', issuer: 'CN=x', not_before: iso(9e5), not_after: iso(-9e5), trusted_by_system: false } }),
    }))
    const banner = await waitFor(() => {
      const b = document.querySelector('[data-banner="certificate"]')
      expect(b).not.toBeNull()
      return b
    })
    expect(banner).toHaveTextContent('The instance presents another TLS certificate.')
    expect(banner).toHaveTextContent('The values below are 2 h old, read before the change: no verdict rests on them.')
    expect(document.querySelector('[data-banner="kept"]')).toBeNull()
    fireEvent.click(within(banner).getByRole('button', { name: 'Review' }))
    expect(await screen.findByRole('dialog', { name: 'Review the certificate of Client A' })).toBeInTheDocument()
  })

  it('the review is offered to a console administrator only', async () => {
    show('/instances/5', routesFor(CLA, stateView('tls_mismatch')), 'fleet_viewer')
    await screen.findByText('The instance presents another TLS certificate.')
    expect(screen.queryByRole('button', { name: 'Review' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Poll now' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'More actions for Client A' })).toBeNull()
  })

  it('no update button, no authorities card', async () => {
    show('/instances/5', routesFor(CLA, stateView('up')))
    await screen.findByRole('heading', { name: 'Posture' })
    expect(screen.queryByRole('button', { name: /Update/ })).toBeNull()
    expect(screen.queryByRole('link', { name: /Update/ })).toBeNull()
    expect(screen.queryByText('Authorities on this instance')).toBeNull()
    expect(screen.queryByText('Trust map')).toBeNull()
    // the cards of the MVP, Nodes and Health checks among them (choice 8)
    expect([...document.querySelectorAll('[data-card]')].map((c) => c.dataset.card)).toEqual(['posture', 'nodes', 'checks', 'identity', 'link', 'history'])
    // the actions menu shows "⋯", not the navigation drawer's three bars
    expect(screen.getByRole('button', { name: 'More actions for Client A' }).querySelector('[data-icon]')).toHaveAttribute('data-icon', 'more')
    fireEvent.click(screen.getByRole('button', { name: 'More actions for Client A' }))
    expect(screen.getByRole('menuitem', { name: 'Edit' })).toBeInTheDocument()
    expect(screen.getByRole('menuitem', { name: 'Remove from the console' })).toBeInTheDocument()
  })

  it('health message is rendered as text', async () => {
    const markup = '<img src=x onerror="window.pwned=1"><b>disk</b> almost full'
    const data = answer({ health: { status: 'degraded', checks: { database: { status: 'ok' }, scheduler: { status: 'error', message: markup }, '<i>odd</i>': { status: 'ok' } } } })
    show('/instances/5', routesFor(CLA, stateView('degraded', { data })))
    const card = (await screen.findByRole('heading', { name: 'Readiness checks' })).closest('section')
    expect(within(card).getByText(`error: ${markup}`)).toBeInTheDocument()
    expect(within(card).getByText('<i>odd</i>')).toBeInTheDocument()
    expect(card.querySelector('img, i, span > b')).toBeNull()
    expect(card.querySelectorAll('img')).toHaveLength(0)
    expect(window.pwned).toBeUndefined()
    expect(within(card).getByText('Scheduler').closest('li').querySelector('[data-verdict]').dataset.verdict).toBe('bad')
    expect(within(card).getByText('Database').closest('li')).toHaveTextContent('OK')
  })

  it('the checks UCM names are written in the interface language', async () => {
    const data = answer({ health: { status: 'ok', checks: { database: { status: 'ok' }, cluster: { status: 'ok' } } } })
    show('/instances/5', routesFor(CLA, stateView('up', { data })))
    const card = (await screen.findByRole('heading', { name: 'Readiness checks' })).closest('section')
    expect(within(card).getByText('Cluster')).toBeInTheDocument()
    expect(within(card).queryByText('cluster')).toBeNull()
  })

  it('readiness checks never say OK on an answer that is not fresh', async () => {
    for (const view of [stateView('down'), stateView('tls_mismatch'), stateView('identity_changed'), stateView('auth_failed'), stateView('up', { fresh: false })]) {
      show('/instances/5', routesFor(CLA, view))
      const card = (await screen.findByRole('heading', { name: 'Readiness checks' })).closest('section')
      expect(card, view.state).toHaveTextContent('Not read')
      expect(within(card).queryByText('OK')).toBeNull()
      expect(card.querySelector('[data-verdict="ok"]')).toBeNull()
      cleanup()
    }
  })

  it('nothing read yet: the first poll is pending', async () => {
    show('/instances/5', routesFor(CLA, { ...stateView('pending'), data: null, last_answer_at: null, fresh: false }))
    expect(await screen.findByText('Nothing read yet: the first poll is pending.')).toBeInTheDocument()
    expect(document.querySelector('[data-banner="kept"]')).toBeNull()
  })

  it('an instance outside the scope and an unknown one give the same page', async () => {
    show('/instances/77', {})
    expect(await screen.findByRole('heading', { level: 1, name: 'This instance could not be read' })).toBeInTheDocument()
    const outside = document.querySelector('#root, body').innerHTML
    expect(screen.getByText('This instance is not in your scope or no longer exists.')).toBeInTheDocument()
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
    show('/instances/not-a-number', {})
    expect(await screen.findByText('This instance is not in your scope or no longer exists.')).toBeInTheDocument()
    expect(document.querySelector('#root, body').innerHTML).toBe(outside)
  })

  it('poll now is disabled while it runs and says the rate limit', async () => {
    let polled = false
    const fetch = show('/instances/5', routesFor(CLA, stateView('up'), {
      'GET /instances/5/state': () => ok(stateView('up', { last_poll_at: polled ? iso(0) : iso(12) })),
      'POST /instances/5/poll': () => {
        if (polled) return [429, { error: { code: 'too_many_requests', message: 'Wait.', retry_after: 10 } }, { 'Retry-After': '10' }]
        polled = true
        return [202, { data: { instance_id: 5 } }]
      },
    }), 'fleet_operator')
    const button = await screen.findByRole('button', { name: 'Poll now' })
    fireEvent.click(button)
    expect(await screen.findByRole('button', { name: 'Polling…' })).toBeDisabled()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Poll now' })).toBeEnabled(), { timeout: 4000 })
    expect(fetch.calls.filter((c) => c.method === 'POST' && c.path === '/instances/5/poll')).toHaveLength(1)
    fireEvent.click(screen.getByRole('button', { name: 'Poll now' }))
    expect(await screen.findByText('This instance was polled less than 10 s ago. Try again in a moment.')).toBeInTheDocument()
  })

  it('posture sentences come from the instance posture', async () => {
    show('/instances/5', routesFor(CLA, stateView('up'), { 'GET /posture/instances/5': ok(postureOf(5, { version: finding('action', 'version_behind', { behind: 2, version: '3.3', current: '3.5' }) })) }))
    expect(await screen.findByText('Two releases behind')).toBeInTheDocument()
  })

  it('a changed identity met when replacing the key opens its review', async () => {
    const changed = [409, { error: { code: 'identity_changed', message: 'Refused.', known: 'a1', reported: 'b2' } }]
    show('/instances/5', routesFor(CLA, stateView('up'), { 'PUT /instances/5/key': changed }))
    fireEvent.click(await screen.findByRole('button', { name: 'Replace the key' }))
    const box = await screen.findByRole('dialog', { name: 'Paste the key of Client A' })
    fireEvent.change(box.querySelector('input[name="api-key"]'), { target: { value: 'ucm_ak_example' } })
    fireEvent.change(box.querySelector('input[name="fresh-code"]'), { target: { value: '123456' } })
    fireEvent.click(within(box).getByRole('button', { name: 'Save' }))
    fireEvent.click(await within(box).findByRole('button', { name: 'Review the identity' }))
    const review = await screen.findByRole('dialog', { name: 'Review the identity of Client A' })
    expect(review.querySelector('[data-id="reported"]')).toHaveTextContent('b2')
  })
})
