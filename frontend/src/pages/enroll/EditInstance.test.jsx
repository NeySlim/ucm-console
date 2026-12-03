import { fireEvent, render, screen, within } from '@testing-library/react'
import EditInstance from './EditInstance.jsx'
import { setCsrfToken } from '../../api/client.js'
import { ToastProvider } from '../../components/Toast.jsx'
import { CERTIFICATE, INSTANCE, server } from './testing.js'

afterEach(() => vi.unstubAllGlobals())

const URL_CHANGE = 'Changing the address or the trust mode erases the stored key: paste it again and confirm the certificate again.'

function open(routes = {}) {
  const fetch = server({
    'POST /instances/probe': (call) => [200, { data: { url: call.body.url, certificate: CERTIFICATE } }],
    'PATCH /instances/7': (call) => [200, { data: { ...INSTANCE, ...call.body, key_erased: 'url' in call.body } }],
    ...routes,
  })
  vi.stubGlobal('fetch', fetch)
  setCsrfToken('csrf')
  const onSaved = vi.fn()
  render(
    <ToastProvider>
      <EditInstance open instance={INSTANCE} onClose={vi.fn()} onSaved={onSaved} />
    </ToastProvider>,
  )
  return { fetch, onSaved }
}

const edit = () => screen.getByRole('dialog', { name: 'Edit Branch office 2' })

describe('EditInstance', () => {
  it('warns that an address change asks for the key again', async () => {
    const { fetch, onSaved } = open()
    expect(screen.queryByText(URL_CHANGE)).toBeNull()
    fireEvent.change(screen.getByLabelText('Address'), { target: { value: 'https://pki3.branch.example.net' } })
    expect(screen.getByText(URL_CHANGE)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Address'), { target: { value: INSTANCE.url } })
    expect(screen.queryByText(URL_CHANGE)).toBeNull()

    // the new address shows its certificate before anything is saved
    fireEvent.change(screen.getByLabelText('Address'), { target: { value: 'https://pki3.branch.example.net' } })
    fireEvent.click(within(edit()).getByRole('button', { name: 'Connect' }))
    expect(await screen.findByText('Certificate fingerprint (SHA-256)')).toBeInTheDocument()
    expect(fetch.calls.some((c) => c.method === 'PATCH')).toBe(false)
    expect(within(edit()).getByRole('button', { name: 'Save' })).toBeDisabled()
    fireEvent.click(screen.getByLabelText('I compared the fingerprint with the instance’s and they match'))
    fireEvent.click(within(edit()).getByRole('button', { name: 'Save' }))
    const confirm = screen.getByRole('dialog', { name: 'Confirm with your second factor' })
    fireEvent.change(within(confirm).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(within(confirm).getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('Branch office 2 was saved.')).toBeInTheDocument()
    const patch = fetch.calls.find((c) => c.method === 'PATCH')
    expect(patch.body).toEqual({ url: 'https://pki3.branch.example.net', trust: { mode: 'pin' }, fingerprint: CERTIFICATE.fingerprint })
    expect(patch.headers['X-Fresh-Code']).toBe('123456')
    expect(onSaved).toHaveBeenCalledWith(expect.objectContaining({ key_erased: true }))
  })

  it('name and labels are saved after a fresh code', async () => {
    const { fetch, onSaved } = open({
      'PATCH /instances/7': (call) => (call.headers['X-Fresh-Code'] === '123456'
        ? [200, { data: { ...INSTANCE, ...call.body, key_erased: false } }]
        : [403, { error: { code: 'fresh_code_required', message: 'Code.' } }]),
    })
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Branch office' } })
    fireEvent.change(screen.getByLabelText('Labels'), { target: { value: 'production, site:lyon' } })
    fireEvent.click(within(edit()).getByRole('button', { name: 'Save' }))
    expect(fetch.calls).toHaveLength(0)
    const confirm = screen.getByRole('dialog', { name: 'Confirm with your second factor' })
    fireEvent.change(within(confirm).getByLabelText('Verification code'), { target: { value: '000000' } })
    fireEvent.click(within(confirm).getByRole('button', { name: 'Save' }))
    expect(await within(confirm).findByText('Incorrect code. Nothing was changed.')).toBeInTheDocument()
    expect(onSaved).not.toHaveBeenCalled()
    fireEvent.change(within(confirm).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(within(confirm).getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('Branch office was saved.')).toBeInTheDocument()
    const patch = fetch.calls.filter((c) => c.method === 'PATCH').at(-1)
    expect(patch.body).toEqual({ name: 'Branch office', labels: ['production', 'site:lyon'] })
    expect(fetch.calls.some((c) => c.path === '/instances/probe')).toBe(false)
  })

  it('the trust mode changes alone, on the certificate presented now', async () => {
    const { fetch, onSaved } = open()
    expect(screen.queryByText(URL_CHANGE)).toBeNull()
    fireEvent.click(within(edit()).getByRole('button', { name: 'Change the trust mode' }))
    expect(screen.getByText(URL_CHANGE)).toBeInTheDocument()
    fireEvent.click(within(edit()).getByRole('button', { name: 'Connect' }))
    expect(await screen.findByText('Certificate fingerprint (SHA-256)')).toBeInTheDocument()
    expect(fetch.calls.find((c) => c.path === '/instances/probe').body).toEqual({ url: INSTANCE.url })
    fireEvent.click(screen.getByLabelText(/Provided CA/))
    fireEvent.change(edit().querySelector('textarea[name="ca-pem"]'), { target: { value: '-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----' } })
    fireEvent.click(screen.getByLabelText('I compared the fingerprint with the instance’s and they match'))
    fireEvent.click(within(edit()).getByRole('button', { name: 'Save' }))
    const confirm = screen.getByRole('dialog', { name: 'Confirm with your second factor' })
    fireEvent.change(within(confirm).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(within(confirm).getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('Branch office 2 was saved.')).toBeInTheDocument()
    const patch = fetch.calls.find((c) => c.method === 'PATCH')
    expect(patch.body).toEqual({ trust: { mode: 'ca', ca_pem: '-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----' }, fingerprint: CERTIFICATE.fingerprint })
    expect(onSaved).toHaveBeenCalled()
  })

  it('the fingerprint is asked only when a trust is sent', async () => {
    const { fetch } = open()
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Branch office' } })
    fireEvent.click(within(edit()).getByRole('button', { name: 'Change the trust mode' }))
    fireEvent.click(within(edit()).getByRole('button', { name: 'Connect' }))
    expect(await screen.findByText('Certificate fingerprint (SHA-256)')).toBeInTheDocument()
    // the mode stays pin: no trust goes, so there is no fingerprint to confirm and no key to erase
    expect(screen.queryByLabelText('I compared the fingerprint with the instance’s and they match')).toBeNull()
    expect(screen.queryByText(URL_CHANGE)).toBeNull()
    fireEvent.click(screen.getByLabelText(/Provided CA/))
    expect(screen.getByText(URL_CHANGE)).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText(/Pinned key/))
    expect(screen.queryByText(URL_CHANGE)).toBeNull()
    fireEvent.click(within(edit()).getByRole('button', { name: 'Save' }))
    const confirm = screen.getByRole('dialog', { name: 'Confirm with your second factor' })
    fireEvent.change(within(confirm).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(within(confirm).getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('Branch office was saved.')).toBeInTheDocument()
    expect(fetch.calls.find((c) => c.method === 'PATCH').body).toEqual({ name: 'Branch office' })
  })

  it('leaving the trust change keeps the other changes', async () => {
    const { fetch } = open()
    fireEvent.change(screen.getByLabelText('Labels'), { target: { value: 'site:lyon' } })
    fireEvent.click(within(edit()).getByRole('button', { name: 'Change the trust mode' }))
    fireEvent.click(within(edit()).getByRole('button', { name: 'Connect' }))
    expect(await screen.findByText('Certificate fingerprint (SHA-256)')).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText(/Provided CA/))
    fireEvent.click(within(edit()).getByRole('button', { name: 'Keep the current trust mode' }))
    expect(screen.queryByText(URL_CHANGE)).toBeNull()
    expect(screen.queryByText('Certificate fingerprint (SHA-256)')).toBeNull()
    expect(screen.getByLabelText('Labels')).toHaveValue('site:lyon')
    fireEvent.click(within(edit()).getByRole('button', { name: 'Save' }))
    const confirm = screen.getByRole('dialog', { name: 'Confirm with your second factor' })
    fireEvent.change(within(confirm).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(within(confirm).getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('Branch office 2 was saved.')).toBeInTheDocument()
    expect(fetch.calls.find((c) => c.method === 'PATCH').body).toEqual({ labels: ['site:lyon'] })
  })
})
