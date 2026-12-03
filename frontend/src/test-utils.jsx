import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { SessionContext, adoptSession, normalizeSession } from './shell/session.jsx'

// Sessions as GET /api/v1/auth/session gives them, for the tests of the shell
export function sessionOf(role, { wholeFleet = role === 'console_admin', labels } = {}) {
  return normalizeSession({
    state: 'active',
    operator: { username: `user-${role}`, display_name: 'Dana Martin', role },
    scope: {
      whole_fleet: wholeFleet,
      instances: 12,
      labels: labels ?? [
        { name: 'env:production', instances: 8 },
        { name: 'client:a', instances: 2 },
      ],
    },
    csrf_token: 'csrf-test-token',
  })
}

/** Renders `ui` under a router at `path` and with `session` adopted (CSRF token, scope choices). */
export function renderWithSession(ui, { session = sessionOf('console_admin'), path = '/overview' } = {}) {
  adoptSession(session)
  return render(
    <MemoryRouter initialEntries={[path]}>
      <SessionContext.Provider value={session}>{ui}</SessionContext.Provider>
    </MemoryRouter>,
  )
}

/** A fetch answering `routes` (path without /api/v1 -> [status, body]); calls are kept in `calls`. */
export function fakeFetch(routes = {}) {
  const calls = []
  const fn = async (url, init = {}) => {
    calls.push({ url: String(url), init })
    const path = new URL(String(url), 'http://console.test').pathname.replace(/^\/api\/v1/, '')
    const [status, body, headers = {}] = routes[path] ?? [404, { error: { code: 'not_found', message: 'Not found.' } }]
    return new Response(body == null ? null : JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json', ...headers },
    })
  }
  fn.calls = calls
  return fn
}
