import { render, screen, waitFor } from '@testing-library/react'
import { SessionProvider, useSession } from './session.jsx'
import { fakeFetch } from '../test-utils.jsx'
import { resetSignInRedirect } from '../api/client.js'

let assign
beforeEach(() => {
  assign = vi.fn()
  vi.stubGlobal('location', { pathname: '/expiry', search: '', assign })
})
afterEach(() => vi.unstubAllGlobals())

function Probe() {
  const session = useSession()
  return <p>{`${session.status}:${session.operator?.role ?? '-'}`}</p>
}

function open(data) {
  resetSignInRedirect()
  vi.stubGlobal('fetch', fakeFetch({ '/auth/session': [200, { data }] }))
  return render(
    <SessionProvider>
      <Probe />
    </SessionProvider>,
  )
}

describe('session', () => {
  it('sends a session that is not active back to sign-in', async () => {
    for (const state of ['anonymous', 'second_factor', 'enrollment']) {
      vi.stubGlobal('location', { pathname: '/expiry', search: '', assign })
      const { unmount } = open({ state, csrf_token: null, idle_minutes: 30, username: 'dana' })
      await waitFor(() => expect(assign).toHaveBeenCalledWith('/sign-in?next=%2Fexpiry'))
      expect(screen.getByText('signedOut:-')).toBeInTheDocument()
      assign.mockClear()
      unmount()
    }
  })

  it('tells sign-in that the session expired', async () => {
    open({ state: 'expired', csrf_token: null, idle_minutes: 30 })
    await waitFor(() => expect(assign).toHaveBeenCalledWith('/sign-in?next=%2Fexpiry&reason=expired'))
    expect(screen.getByText('signedOut:-')).toBeInTheDocument()
  })

  it('does nothing once unmounted', async () => {
    const fetch = fakeFetch({ '/auth/session': [200, { data: { state: 'anonymous', csrf_token: null } }] })
    vi.stubGlobal('fetch', fetch)
    const { unmount } = render(
      <SessionProvider>
        <Probe />
      </SessionProvider>,
    )
    unmount()
    await waitFor(() => expect(fetch.calls).toHaveLength(1))
    await new Promise((r) => setTimeout(r, 20))
    expect(assign).not.toHaveBeenCalled()
  })

  it('adopts an active session', async () => {
    open({
      state: 'active',
      csrf_token: 'c',
      idle_minutes: 30,
      username: 'dana',
      operator: { id: 1, username: 'dana', display_name: 'Dana Martin', role: 'fleet_viewer' },
    })
    expect(await screen.findByText('ready:fleet_viewer')).toBeInTheDocument()
    expect(assign).not.toHaveBeenCalled()
  })
})
