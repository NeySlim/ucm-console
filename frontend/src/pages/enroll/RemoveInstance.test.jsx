import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import RemoveInstance from './RemoveInstance.jsx'
import { setCsrfToken } from '../../api/client.js'
import { ToastProvider } from '../../components/Toast.jsx'
import { INSTANCE, refusal, server } from './testing.js'

afterEach(() => vi.unstubAllGlobals())

function open(answer) {
  const fetch = server({ 'DELETE /instances/7': answer })
  vi.stubGlobal('fetch', fetch)
  setCsrfToken('csrf')
  const onClose = vi.fn()
  const onRemoved = vi.fn()
  render(
    <ToastProvider>
      <RemoveInstance open instance={INSTANCE} onClose={onClose} onRemoved={onRemoved} />
    </ToastProvider>,
  )
  const dialog = screen.getByRole('dialog', { name: 'Remove Branch office 2?' })
  return { fetch, onClose, onRemoved, dialog }
}

const type = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } })

describe('RemoveInstance', () => {
  it('needs the exact name', async () => {
    const { fetch, dialog, onRemoved } = open([200, { data: { id: 7, removed: true, revocation: 'revoked' } }])
    const remove = within(dialog).getByRole('button', { name: 'Remove' })
    expect(screen.getByText(/Nothing on the instance is deleted\./)).toBeInTheDocument()
    expect(remove).toBeDisabled()
    type('Type the name of the instance to confirm', 'branch office 2')
    type('Verification code', '123456')
    expect(remove).toBeDisabled()
    type('Type the name of the instance to confirm', 'Branch office')
    expect(remove).toBeDisabled()
    type('Type the name of the instance to confirm', 'Branch office 2')
    type('Verification code', '')
    expect(remove).toBeDisabled()
    // Enter in a field does not go around the button
    fireEvent.submit(dialog.querySelector('form'))
    expect(fetch.calls).toHaveLength(0)
    type('Verification code', '123456')
    expect(remove).toBeEnabled()
    fireEvent.click(remove)
    expect(await screen.findByText('Branch office 2 was removed and its key revoked.')).toBeInTheDocument()
    const call = fetch.calls[0]
    expect(call.method).toBe('DELETE')
    expect(call.body).toEqual({ name: 'Branch office 2' })
    expect(call.headers['X-Fresh-Code']).toBe('123456')
    expect(onRemoved).toHaveBeenCalledWith(expect.objectContaining({ revocation: 'revoked' }))
  })

  it('says when the key is left to revoke', async () => {
    const { dialog, onRemoved, onClose } = open([200, { data: { id: 7, removed: true, revocation: 'unreachable', key_prefix: 'ucm_ak_01234' } }])
    type('Type the name of the instance to confirm', 'Branch office 2')
    type('Verification code', '123456')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Remove' }))
    expect(await within(dialog).findByText('Branch office 2 was removed, but the instance did not answer: revoke the key ucm_ak_01234 on the instance yourself.')).toBeInTheDocument()
    // the warning stays until the operator closes it
    expect(onClose).not.toHaveBeenCalled()
    expect(onRemoved).not.toHaveBeenCalled()
    expect(screen.queryByText('Branch office 2 was removed and its key revoked.')).toBeNull()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Close the window' }))
    await waitFor(() => expect(onRemoved).toHaveBeenCalledWith(expect.objectContaining({ revocation: 'unreachable' })))
    expect(onClose).toHaveBeenCalled()
  })

  it('a refused code changes nothing and empties the code', async () => {
    const { dialog, onRemoved } = open(refusal(403, 'fresh_code_required'))
    type('Type the name of the instance to confirm', 'Branch office 2')
    type('Verification code', '000000')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Remove' }))
    expect(await screen.findByText('Incorrect code. Nothing was changed.')).toBeInTheDocument()
    expect(screen.getByLabelText('Verification code')).toHaveValue('')
    expect(onRemoved).not.toHaveBeenCalled()
  })
})
