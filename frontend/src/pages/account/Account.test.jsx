import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import Account from './index.jsx'
import { renderWithSession } from '../../test-utils.jsx'

afterEach(() => vi.unstubAllGlobals())

const NOW = Math.floor(Date.now() / 1000)
const HERE = { id: 'a1', state: 'active', created_at: NOW - 600, last_seen: NOW - 5, address: '192.0.2.10', user_agent: 'Firefox', current: true }
const THERE = { id: 'b2', state: 'active', created_at: NOW - 900, last_seen: NOW - 300, address: '192.0.2.20', user_agent: 'Chrome', current: false }

/** The account routes, with the sessions as the server holds them; DELETE /account/sessions keeps the current one. */
function server() {
  let sessions = [HERE, THERE]
  const calls = []
  const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
  const fetch = async (url, init = {}) => {
    const path = new URL(String(url), 'http://console.test').pathname.replace(/^\/api\/v1/, '')
    calls.push({ path, method: init.method, headers: init.headers })
    if (path === '/auth/session') return json(200, { data: { state: 'active', operator: { id: 1, username: 'dana', display_name: 'Dana Martin', role: 'fleet_viewer', second_factor_since: 1764763200 } } })
    if (path === '/account/backup-codes') return json(200, { data: { remaining: 8 } })
    if (path === '/account/sessions' && init.method === 'DELETE') {
      if (!init.headers['X-Fresh-Code']) return json(403, { error: { code: 'fresh_code_required', message: 'Code.' } })
      const closed = sessions.filter((s) => !s.current).length
      sessions = sessions.filter((s) => s.current)
      return json(200, { data: { closed } })
    }
    if (path === '/account/sessions') return json(200, { data: sessions })
    if (path === '/account/password' && init.method === 'PUT') return json(409, { error: { code: 'changed', message: 'Changed.' } })
    return json(404, { error: { code: 'not_found', message: 'Not found.' } })
  }
  return { fetch, calls }
}

describe('Account', () => {
  it('closing other sessions keeps this one', async () => {
    const { fetch, calls } = server()
    vi.stubGlobal('fetch', fetch)
    renderWithSession(<Account />, { path: '/account' })
    expect(await screen.findByText('192.0.2.20')).toBeInTheDocument()
    expect(screen.getByText('8 backup codes left')).toBeInTheDocument()
    expect(screen.getByText(/^Authenticator app, set up on .*2025/)).toBeInTheDocument()
    expect(screen.getByLabelText('Current password')).toHaveAttribute('autocomplete', 'current-password')
    expect(screen.getByLabelText('New password')).toHaveAttribute('autocomplete', 'new-password')

    fireEvent.click(screen.getByRole('button', { name: 'Close the other sessions' }))
    const dialog = screen.getByRole('dialog', { name: 'Confirm with your second factor' })
    fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Confirm' }))

    expect(await screen.findByText('Your other sessions were closed.')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText('192.0.2.20')).toBeNull())
    expect(screen.getByText('192.0.2.10')).toBeInTheDocument()
    expect(screen.getByText('This session')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).toBeNull()
    const close = calls.find((c) => c.method === 'DELETE')
    expect(close.path).toBe('/account/sessions')
    expect(close.headers['X-Fresh-Code']).toBe('123456')
    expect(close.headers['X-CSRF-Token']).toBe('csrf-test-token')
    expect(screen.getByRole('button', { name: 'Close the other sessions' })).toBeDisabled()
  })

  it('a password changed meanwhile asks to try again', async () => {
    const { fetch, calls } = server()
    vi.stubGlobal('fetch', fetch)
    renderWithSession(<Account />, { path: '/account' })
    await screen.findByText('192.0.2.20')
    fireEvent.change(screen.getByLabelText('Current password'), { target: { value: 'the current passphrase' } })
    fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'a brand new passphrase' } })
    fireEvent.click(screen.getByRole('button', { name: 'Change the password' }))
    const dialog = screen.getByRole('dialog', { name: 'Confirm with your second factor' })
    fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Confirm' }))

    const notice = await screen.findByText('Your password changed in the meantime. Try again.')
    expect(notice).toHaveClass('is-bad')
    expect(calls.find((c) => c.method === 'PUT').path).toBe('/account/password')
    expect(screen.getByLabelText('New password')).toHaveValue('a brand new passphrase')
  })
})
