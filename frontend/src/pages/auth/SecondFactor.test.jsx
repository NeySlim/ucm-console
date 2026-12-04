import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import SecondFactor from './SecondFactor.jsx'
import { ToastProvider } from '../../components/Toast.jsx'
import { fakeFetch } from '../../test-utils.jsx'

afterEach(() => vi.unstubAllGlobals())

function open(answer, props = {}) {
  const fetch = fakeFetch({ '/auth/second-factor': answer })
  vi.stubGlobal('fetch', fetch)
  const onAnswer = vi.fn()
  const onBack = vi.fn()
  render(
    <ToastProvider>
      <SecondFactor username="dana" onAnswer={onAnswer} onBack={onBack} {...props} />
    </ToastProvider>,
  )
  return { fetch, onAnswer, onBack }
}

describe('SecondFactor', () => {
  it('switches to a backup code and back', () => {
    open([200, { data: {} }])
    expect(screen.getByText('Signing in as dana')).toBeInTheDocument()
    const app = screen.getByLabelText('Verification code')
    expect(app).toHaveAttribute('inputmode', 'numeric')
    expect(app).toHaveAttribute('autocomplete', 'one-time-code')
    expect(screen.getByText('Enter the 6-digit code from your authenticator app.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Use a backup code' }))
    // the lead follows the field: a backup code is not a 6-digit code
    expect(screen.queryByText('Enter the 6-digit code from your authenticator app.')).toBeNull()
    expect(screen.getByText('Enter one of the backup codes you saved when you set up the second factor.')).toBeInTheDocument()
    expect(screen.queryByLabelText('Verification code')).toBeNull()
    const backup = screen.getByLabelText('Backup code')
    expect(backup).toHaveAttribute('autocomplete', 'one-time-code')
    expect(backup).not.toHaveAttribute('inputmode')
    fireEvent.click(screen.getByRole('button', { name: 'Use the authenticator app' }))
    expect(screen.getByLabelText('Verification code')).toBeInTheDocument()
    expect(screen.queryByLabelText('Backup code')).toBeNull()
  })

  it('shows backup codes left', async () => {
    const { fetch, onAnswer } = open([200, { data: { state: 'active', backup_codes_left: 7, csrf_token: 'c' } }])
    fireEvent.click(screen.getByRole('button', { name: 'Use a backup code' }))
    fireEvent.change(screen.getByLabelText('Backup code'), { target: { value: 'ABCD-EFGH-IJKL-MNOP' } })
    fireEvent.click(screen.getByRole('button', { name: 'Verify' }))
    expect(await screen.findByText('7 backup codes left after this one.')).toBeInTheDocument()
    expect(onAnswer).toHaveBeenCalledWith(expect.objectContaining({ state: 'active' }))
    expect(JSON.parse(fetch.calls[0].init.body)).toEqual({ code: 'ABCD-EFGH-IJKL-MNOP' })
  })

  it('sends the code at the sixth digit and reads a refusal', async () => {
    const { fetch } = open([401, { error: { code: 'refused', message: 'No.' } }])
    fireEvent.change(screen.getByLabelText('Verification code'), { target: { value: '12345' } })
    expect(fetch.calls).toHaveLength(0)
    fireEvent.change(screen.getByLabelText('Verification code'), { target: { value: '123456' } })
    expect(await screen.findByText('Incorrect code. A code can be used only once.')).toBeInTheDocument()
    expect(fetch.calls).toHaveLength(1)
    // a TOTP code gives no count of backup codes
    expect(screen.queryByText(/backup codes left/)).toBeNull()
  })

  it('goes back to the password when the sign-in timed out', async () => {
    const { onBack } = open([401, { error: { code: 'no_pending_sign_in', message: 'Sign in first.' } }])
    fireEvent.change(screen.getByLabelText('Verification code'), { target: { value: '123456' } })
    await waitFor(() => expect(onBack).toHaveBeenCalledWith('expired'))
  })
})
