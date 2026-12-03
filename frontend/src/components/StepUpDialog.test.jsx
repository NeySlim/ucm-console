import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import StepUpDialog from './StepUpDialog.jsx'
import { api, setCsrfToken } from '../api/client.js'
import { fakeFetch } from '../test-utils.jsx'

afterEach(() => vi.unstubAllGlobals())

function open(answer) {
  const fetch = fakeFetch({ '/account/backup-codes': answer })
  vi.stubGlobal('fetch', fetch)
  setCsrfToken('csrf')
  const onDone = vi.fn()
  const onError = vi.fn()
  render(
    <StepUpDialog open onConfirm={(code) => api.post('/account/backup-codes', undefined, { scope: false, freshCode: code })} onDone={onDone} onError={onError} onClose={vi.fn()} />,
  )
  return { fetch, onDone, onError }
}

function confirm(code) {
  fireEvent.change(screen.getByLabelText('Verification code'), { target: { value: code } })
  fireEvent.click(screen.getByRole('button', { name: 'Confirm' }))
}

describe('StepUpDialog', () => {
  it('keeps the dialog open on refusal', async () => {
    const { fetch, onDone, onError } = open([403, { error: { code: 'fresh_code_required', message: 'No.' } }])
    expect(screen.getByRole('dialog', { name: 'Confirm with your second factor' })).toBeInTheDocument()
    expect(screen.getByText('This change needs a fresh code from your authenticator app.')).toBeInTheDocument()
    confirm('000000')
    expect(await screen.findByText('Incorrect code. Nothing was changed.')).toBeInTheDocument()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(screen.getByLabelText('Verification code')).toHaveValue('')
    expect(fetch.calls[0].init.headers['X-Fresh-Code']).toBe('000000')
    expect(onDone).not.toHaveBeenCalled()
    expect(onError).not.toHaveBeenCalled()
  })

  it('resolves on success', async () => {
    const { fetch, onDone } = open([200, { data: { backup_codes: ['AAAA-BBBB-CCCC-DDDD'] } }])
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }))
    expect(screen.getByText('Enter the 6-digit code.')).toBeInTheDocument()
    expect(fetch.calls).toHaveLength(0)
    confirm(' 654321 ')
    await waitFor(() => expect(onDone).toHaveBeenCalledWith({ backup_codes: ['AAAA-BBBB-CCCC-DDDD'] }))
    expect(fetch.calls[0].init.headers['X-Fresh-Code']).toBe('654321')
    expect(screen.getByLabelText('Verification code')).toHaveAttribute('autocomplete', 'one-time-code')
  })

  it('says the lock and its delay, not a wrong code', async () => {
    const { onDone, onError } = open([429, { error: { code: 'locked', message: 'x', retry_after: 600 } }, { 'Retry-After': '600' }])
    confirm('123456')
    expect(await screen.findByText('Too many failed attempts. Try again in 10 min.')).toBeInTheDocument()
    expect(screen.queryByText('Incorrect code. Nothing was changed.')).toBeNull()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(onDone).not.toHaveBeenCalled()
    expect(onError).not.toHaveBeenCalled()
  })
})
