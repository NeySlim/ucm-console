import { fireEvent, render, screen, within } from '@testing-library/react'
import ReviewCertificate from './ReviewCertificate.jsx'
import { setCsrfToken } from '../../api/client.js'
import { ToastProvider } from '../../components/Toast.jsx'
import { CERTIFICATE, INSTANCE, NEW_PIN, server } from './testing.js'

afterEach(() => vi.unstubAllGlobals())

const PRESENTED = { ...CERTIFICATE, fingerprint: 'c0ffee00'.repeat(8), public_key_sha256: NEW_PIN }

function open() {
  const fetch = server({
    'POST /instances/probe': [200, { data: { url: INSTANCE.url, certificate: PRESENTED } }],
    'POST /instances/7/trust': [200, { data: { ...INSTANCE, public_key_sha256: NEW_PIN } }],
  })
  vi.stubGlobal('fetch', fetch)
  setCsrfToken('csrf')
  const onTrusted = vi.fn()
  render(
    <ToastProvider>
      <ReviewCertificate open instance={INSTANCE} onClose={vi.fn()} onTrusted={onTrusted} />
    </ToastProvider>,
  )
  return { fetch, onTrusted, dialog: screen.getByRole('dialog', { name: 'Review the certificate of Branch office 2' }) }
}

const pairs = (hex) => hex.toUpperCase().match(/.{2}/g).join(':')

describe('ReviewCertificate', () => {
  it('shows confirmed and presented fingerprints', async () => {
    const { dialog } = open()
    expect(await within(dialog).findByText(pairs(NEW_PIN))).toBeInTheDocument()
    const confirmed = within(dialog).getByText('Confirmed public key (SHA-256)')
    const presented = within(dialog).getByText('Public key presented now (SHA-256)')
    expect(confirmed.nextElementSibling).toHaveTextContent(pairs(INSTANCE.public_key_sha256))
    expect(presented.nextElementSibling).toHaveTextContent(pairs(NEW_PIN))
    // and the certificate itself, to compare with what the instance shows
    expect(within(dialog).getByText(pairs(PRESENTED.fingerprint))).toBeInTheDocument()
    expect(within(dialog).getAllByText('CN=pki2.branch.example.net')).toHaveLength(2)
  })

  it('nothing is sent without a code', async () => {
    const { fetch, dialog, onTrusted } = open()
    await within(dialog).findByText(pairs(NEW_PIN))
    const trust = within(dialog).getByRole('button', { name: 'Trust the new key' })
    expect(trust).toBeDisabled()
    fireEvent.click(within(dialog).getByLabelText('I compared the fingerprint with the instance’s and they match'))
    expect(trust).toBeDisabled()
    fireEvent.submit(dialog.querySelector('form'))
    expect(await within(dialog).findByText('Enter the 6-digit code.')).toBeInTheDocument()
    expect(fetch.calls.some((c) => c.path === '/instances/7/trust')).toBe(false)
    expect(onTrusted).not.toHaveBeenCalled()

    fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(trust)
    expect(await screen.findByText('The new key of Branch office 2 is trusted.')).toBeInTheDocument()
    const call = fetch.calls.find((c) => c.path === '/instances/7/trust')
    expect(call.body).toEqual({ fingerprint: PRESENTED.fingerprint })
    expect(call.headers['X-Fresh-Code']).toBe('123456')
  })
})
