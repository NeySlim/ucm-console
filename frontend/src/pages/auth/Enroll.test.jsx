import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import Enroll from './Enroll.jsx'
import { fakeFetch } from '../../test-utils.jsx'

const SECRET = 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP'
const CODES = ['AAAA-BBBB-CCCC-DDDD', 'EEEE-FFFF-GGGG-HHHH']
const ROUTES = {
  '/auth/enroll/password': [200, { data: { state: 'enrollment', must_change_password: false, csrf_token: 'c' } }],
  '/auth/enroll/totp': [200, { data: { secret: SECRET, otpauth_uri: `otpauth://totp/x?secret=${SECRET}`, qr_code: 'data:image/svg+xml;base64,PHN2Zy8+' } }],
  '/auth/enroll/totp/confirm': [200, { data: { state: 'active', backup_codes: CODES, csrf_token: 'c' } }],
}

afterEach(() => vi.unstubAllGlobals())

function paths(fetch) {
  return fetch.calls.map((c) => new URL(c.url, 'http://console.test').pathname.replace('/api/v1', ''))
}

describe('Enroll', () => {
  it('asks for a new password first when temporary', async () => {
    const fetch = fakeFetch(ROUTES)
    vi.stubGlobal('fetch', fetch)
    render(<Enroll mustChange onDone={vi.fn()} onLost={vi.fn()} />)
    expect(screen.getByRole('heading', { name: 'Choose your password' })).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: 'QR code of the authenticator key' })).toBeNull()
    const field = screen.getByLabelText('New password')
    expect(field).toHaveValue('')
    expect(field).toHaveAttribute('autocomplete', 'new-password')
    expect(fetch.calls).toHaveLength(0)
    fireEvent.change(field, { target: { value: 'short' } })
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }))
    expect(screen.getByText('A password has 12 to 1024 characters.')).toBeInTheDocument()
    fireEvent.change(field, { target: { value: 'a much better passphrase' } })
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }))
    expect(await screen.findByRole('heading', { name: 'Set up your second factor' })).toBeInTheDocument()
    await waitFor(() => expect(paths(fetch)).toEqual(['/auth/enroll/password', '/auth/enroll/totp']))
  })

  it('continue is disabled until codes are saved', async () => {
    const fetch = fakeFetch(ROUTES)
    vi.stubGlobal('fetch', fetch)
    const onDone = vi.fn()
    render(<Enroll onDone={onDone} onLost={vi.fn()} />)
    expect(await screen.findByRole('img', { name: 'QR code of the authenticator key' })).toBeInTheDocument()
    expect(screen.getByText('JBSW Y3DP EHPK 3PXP JBSW Y3DP EHPK 3PXP')).toBeInTheDocument()
    const code = screen.getByLabelText('Verification code')
    expect(code).toHaveAttribute('autocomplete', 'one-time-code')
    fireEvent.change(code, { target: { value: '123456' } })
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }))
    expect(await screen.findByRole('heading', { name: 'Backup codes' })).toBeInTheDocument()
    for (const c of CODES) expect(screen.getByText(c)).toBeInTheDocument()
    const go = screen.getByRole('button', { name: 'Continue to the console' })
    expect(go).toBeDisabled()
    fireEvent.click(screen.getByLabelText('I have saved my backup codes'))
    expect(go).toBeEnabled()
    fireEvent.click(go)
    expect(onDone).toHaveBeenCalledTimes(1)
    // shown once, kept nowhere in the browser
    const stored = [localStorage, sessionStorage].flatMap((s) => Object.keys(s).map((k) => s.getItem(k))).join('\n')
    for (const secret of [SECRET, ...CODES]) expect(stored).not.toContain(secret)
    expect(document.cookie).not.toContain(SECRET)
  })

  it('says a refusal it does not know as such, never as a weak password or a wrong code', async () => {
    const answers = [
      [409, { error: { code: 'password_already_changed', message: 'x' } }],
      [429, { error: { code: 'too_many_requests', message: 'x' } }],
    ]
    for (const answer of answers) {
      vi.stubGlobal('fetch', fakeFetch({ ...ROUTES, '/auth/enroll/password': answer }))
      const { unmount } = render(<Enroll mustChange onDone={vi.fn()} onLost={vi.fn()} />)
      fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'a much better passphrase' } })
      fireEvent.click(screen.getByRole('button', { name: 'Confirm' }))
      expect(await screen.findByText('The console did not accept this step. Try again.')).toBeInTheDocument()
      expect(screen.queryByText('A password has 12 to 1024 characters.')).toBeNull()
      unmount()
    }
    vi.stubGlobal('fetch', fakeFetch({ ...ROUTES, '/auth/enroll/totp/confirm': [429, { error: { code: 'too_many_requests', message: 'x' } }] }))
    render(<Enroll onDone={vi.fn()} onLost={vi.fn()} />)
    await screen.findByRole('img', { name: 'QR code of the authenticator key' })
    fireEvent.change(screen.getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }))
    expect(await screen.findByText('The console did not accept this step. Try again.')).toBeInTheDocument()
    expect(screen.queryByText('Incorrect code. A code can be used only once.')).toBeNull()
  })
})
