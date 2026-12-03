import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import SignIn from './index.jsx'
import { fakeFetch } from '../../test-utils.jsx'

afterEach(() => vi.unstubAllGlobals())

function open(session, path = '/sign-in') {
  vi.stubGlobal('fetch', fakeFetch({ '/auth/session': session, '/auth/enroll/totp': [200, { data: { secret: 'JBSWY3DPEHPK3PXP', qr_code: '' } }] }))
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/sign-in/*" element={<SignIn />} />
        <Route path="/overview" element={<p>overview</p>} />
        <Route path="/alerts" element={<p>alerts</p>} />
        <Route path="*" element={<p>elsewhere</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('SignIn', () => {
  it('resumes the step the server holds', async () => {
    const { unmount } = open([200, { data: { state: 'second_factor', username: 'dana', csrf_token: 'c' } }])
    expect(await screen.findByRole('heading', { name: 'Second factor' })).toBeInTheDocument()
    expect(screen.getByText('Signing in as dana')).toBeInTheDocument()
    unmount()
    open([200, { data: { state: 'enrollment', username: 'dana', must_change_password: true, second_factor_enrolled: false, csrf_token: 'c' } }])
    expect(await screen.findByRole('heading', { name: 'Choose your password' })).toBeInTheDocument()
  })

  it('tells why the sign-in is asked again', async () => {
    const { unmount } = open([200, { data: { state: 'anonymous', csrf_token: null } }], '/sign-in?next=%2Falerts&reason=expired')
    expect(await screen.findByText('Your session expired after inactivity. Sign in again.')).toBeInTheDocument()
    unmount()
    open([200, { data: { state: 'anonymous', csrf_token: null } }], '/sign-in?reason=signed-out')
    expect(await screen.findByText('You are signed out.')).toBeInTheDocument()
  })

  it('goes on to the page asked for once signed in', async () => {
    const active = [200, { data: { state: 'active', csrf_token: 'c', operator: { id: 1, username: 'dana', role: 'fleet_viewer' } } }]
    const { unmount } = open(active, '/sign-in?next=%2Falerts')
    expect(await screen.findByText('alerts')).toBeInTheDocument()
    unmount()
    // another site is never a next step
    open(active, '/sign-in?next=%2F%2Fevil.example')
    expect(await screen.findByText('overview')).toBeInTheDocument()
  })
})
