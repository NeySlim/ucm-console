import { fireEvent, render, screen, within } from '@testing-library/react'
import Diagnostic from './Diagnostic.jsx'
import AddInstance from './Wizard.jsx'
import { issueOf } from './diagnostics.js'
import { ApiError, setCsrfToken } from '../../api/client.js'
import { ToastProvider } from '../../components/Toast.jsx'
import { CERTIFICATE, INSTANCE, KEY, refusal, server } from './testing.js'

afterEach(() => vi.unstubAllGlobals())

const failure = (status, code, extra = {}) => Object.assign(new ApiError(status, code, 'Refused.'), { extra })
const CONTEXT = { address: '198.51.100.20', url: 'https://pki.example.com', since: '10:42' }

// The 21 texts of the diagnostics (screens §4.7), each from the answer the console gives
const CASES = [
  ['down', failure(502, 'down', { params: { reason: 'connection closed' } }), 'No answer since 10:42: connection closed.'],
  ['timeout', failure(502, 'timeout', { params: { seconds: 5 } }), 'The instance did not answer within 5 s.'],
  ['connect', failure(502, 'connect', { params: { url: 'https://pki.example.com', reason: 'Connection refused' } }), 'The console could not connect to https://pki.example.com: Connection refused.'],
  ['tlsUntrusted', failure(502, 'tlsUntrusted', { params: { reason: 'self-signed certificate' } }), 'The certificate presented is not trusted: self-signed certificate.'],
  ['tlsMismatch', failure(502, 'tlsMismatch'), 'The instance presents a different key from the one confirmed. The console sends no authenticated request until an administrator reviews it.'],
  ['tlsReview', failure(502, 'tlsMismatch'), 'Review the certificate'],
  ['identity', failure(409, 'identity_changed', { known: 'a1', reported: 'b2' }), 'The instance at this address now reports another instance ID. Actions are suspended: the database may have been restored or copied.'],
  ['identityReview', failure(409, 'identity_changed', { known: 'a1', reported: 'b2' }), 'Review the identity'],
  ['401', failure(502, '401'), 'The API key was refused (401). It may be revoked, expired or mistyped.'],
  ['403network', failure(502, '403network'), 'The key is not allowed from the console’s address 198.51.100.20 (403). Add it to the key’s allowed networks on the instance.'],
  ['403allowlist', failure(502, '403allowlist'), 'The instance’s administration access list refuses the console’s address 198.51.100.20 (403).'],
  ['503', failure(502, '503', { params: { reason: 'encryption key missing' } }), 'The instance is in safe mode: encryption key missing.'],
  ['redirect', failure(502, 'redirect', { params: { location: 'https://login.example.com/' } }), 'The instance answered with a redirect to https://login.example.com/. The console does not follow redirects: enter the final address.'],
  ['noRoute', failure(502, 'noRoute'), 'This instance has no state route: UCM 3.1 or later is required.'],
  ['schema', failure(502, 'schema', { params: { schema: '2' } }), 'The instance reports state schema 2, which this console does not read. Update the console.'],
  ['tooLarge', failure(502, 'tooLarge', { params: { size: 1048576 } }), 'The answer is larger than 1 MiB and was refused.'],
  ['invalid', failure(502, 'invalid'), 'The answer does not match the state contract.'],
  ['forbiddenAddress', failure(400, 'forbiddenAddress', { params: { address: '127.0.0.1' } }), 'This address is refused: loopback, link-local and cloud metadata addresses are not allowed.'],
  ['keyTooWide', failure(400, 'keyTooWide', { scopes: ['write:apikeys', 'admin:*'] }), 'This key carries more than the console needs (write:apikeys, admin:*). Create a key with read:instance alone, or with the Instance management (fleet console) preset if the console starts backups and updates.'],
  ['keyNotFound', failure(400, 'keyNotFound'), 'The key could not be found among its owner’s keys. Paste the full key as the instance showed it.'],
  ['duplicate', failure(409, 'duplicate', { instance: { id: 3, name: 'Production PKI', url: 'https://pki.example.com' } }), 'This instance is already in the console as Production PKI (https://pki.example.com).'],
]

describe('Diagnostic', () => {
  it('a missing scope gives the advice of a key too wide', () => {
    render(<Diagnostic issue={issueOf(failure(400, 'keyMissingScope', { scopes: ['read:instance'] }), CONTEXT)} />)
    expect(screen.getByRole('alert')).toHaveTextContent('This key lacks read:instance, which the console needs. Create a key with read:instance alone, or with the Instance management (fleet console) preset if the console starts backups and updates.')
  })

  it('lists the 21 texts of the screens', () => {
    expect(CASES.map(([key]) => key)).toHaveLength(21)
    expect(new Set(CASES.map(([key]) => key)).size).toBe(21)
  })

  it.each(CASES)('each diagnostic code has its text: %s', (key, error, text) => {
    const onReview = vi.fn()
    render(<Diagnostic issue={issueOf(error, CONTEXT)} onReview={onReview} />)
    const band = screen.getByRole('alert')
    if (key.endsWith('Review')) {
      fireEvent.click(within(band).getByRole('button', { name: text }))
      expect(onReview).toHaveBeenCalled()
    } else {
      expect(within(band).getByText(text)).toBeInTheDocument()
    }
    // a verdict is never told by its colour alone
    expect(band.querySelector('svg[data-icon]')).not.toBeNull()
  })

  it.each([
    ['403network', 'The key is not allowed from the console’s address (403). Add it to the key’s allowed networks on the instance.'],
    ['403allowlist', 'The instance’s administration access list refuses the console’s address (403).'],
  ])('without a console address the %s text names none', (code, text) => {
    render(<Diagnostic issue={issueOf(failure(502, code), { ...CONTEXT, address: '' })} />)
    // exact text: a blank where the address was would read the same once whitespace is collapsed
    expect(screen.getByRole('alert').querySelector('p').textContent).toBe(text)
  })

  it('a code it does not know is said as a failure with its code, never as the server’s words', () => {
    render(<Diagnostic issue={issueOf(failure(500, 'boom', {}), CONTEXT)} />)
    expect(screen.getByRole('alert')).toHaveTextContent('The console could not complete this action (boom).')
    expect(screen.queryByText('Refused.')).toBeNull()
  })

  it('parameters from an instance are text, never markup', () => {
    const { container } = render(<Diagnostic issue={issueOf(failure(502, '503', { params: { reason: '<img src=x onerror=alert(1)>' } }), CONTEXT)} />)
    expect(container.ownerDocument.querySelector('img')).toBeNull()
    expect(screen.getByRole('alert')).toHaveTextContent('<img src=x onerror=alert(1)>')
  })
})

function wizard(routes) {
  const fetch = server({
    'POST /instances/probe': (call) => [200, { data: { url: call.body.url, certificate: CERTIFICATE } }],
    ...routes,
  })
  vi.stubGlobal('fetch', fetch)
  setCsrfToken('csrf')
  render(
    <ToastProvider>
      <AddInstance onClose={vi.fn()} />
    </ToastProvider>,
  )
  return fetch
}

const dialog = () => screen.getByRole('dialog', { name: 'Add an instance' })
const button = (name) => within(dialog()).getByRole('button', { name })

async function toKey() {
  fireEvent.change(screen.getByLabelText('Address'), { target: { value: 'https://pki2.branch.example.net' } })
  fireEvent.click(button('Connect'))
  await screen.findByText('Certificate fingerprint (SHA-256)')
  fireEvent.click(screen.getByLabelText('I compared the fingerprint with the instance’s and they match'))
  fireEvent.click(button('Next'))
}

async function add() {
  fireEvent.change(screen.getByLabelText('API key'), { target: { value: KEY } })
  fireEvent.change(screen.getByLabelText('Verification code'), { target: { value: '123456' } })
  fireEvent.click(button('Add the instance'))
}

describe('Diagnostics in the add wizard', () => {
  it('blocking diagnostics disable submit', async () => {
    wizard({ 'POST /instances': refusal(400, 'keyTooWide', { scopes: ['write:apikeys'] }) })
    await toKey()
    await add()
    expect(await screen.findByText(/This key carries more than the console needs \(write:apikeys\)/)).toBeInTheDocument()
    expect(button('Add the instance')).toBeDisabled()
    // another key is what may lift it
    fireEvent.change(screen.getByLabelText('API key'), { target: { value: `${KEY}x` } })
    expect(button('Add the instance')).toBeEnabled()
  })

  it('blocking diagnostics disable submit: duplicate and refused address', async () => {
    wizard({
      'POST /instances': refusal(409, 'duplicate', { instance: { id: 3, name: 'Production PKI', url: 'https://pki.example.com' } }),
    })
    await toKey()
    await add()
    expect(await screen.findByText('This instance is already in the console as Production PKI (https://pki.example.com).')).toBeInTheDocument()
    // the address is what makes it a duplicate: back on its step, the key left behind
    expect(screen.getByText('Step 1 of 3')).toBeInTheDocument()
    expect(screen.getByLabelText('Address')).toHaveAttribute('aria-invalid', 'true')
    expect(button('Connect')).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Address'), { target: { value: 'https://pki4.branch.example.net' } })
    expect(button('Connect')).toBeEnabled()
  })

  it('blocking diagnostics disable submit: a loopback address', async () => {
    wizard({ 'POST /instances/probe': refusal(400, 'forbiddenAddress', { params: { address: '127.0.0.1' } }) })
    fireEvent.change(screen.getByLabelText('Address'), { target: { value: 'https://127.0.0.1:8443' } })
    fireEvent.click(button('Connect'))
    expect(await screen.findByText(/This address is refused: loopback/)).toBeInTheDocument()
    expect(button('Connect')).toBeDisabled()
  })

  it('warnings do not', async () => {
    const fetch = wizard({
      'POST /instances': [201, { data: { ...INSTANCE, key_scopes: ['read:instance', 'read:settings'], warnings: [{ code: 'read_settings' }, { code: 'key_no_network' }, { code: 'key_no_expiry' }, { code: 'legacy_instance' }] } }],
    })
    await toKey()
    await add()
    // the add went through: each warning is a line of its result, beside what was read
    expect(await screen.findByText(/was added\. Its first poll is under way\./)).toBeInTheDocument()
    expect(fetch.calls.filter((c) => c.method === 'POST' && c.path === '/instances')).toHaveLength(1)
    const checks = dialog().querySelectorAll('.check-line[data-tone="warn"]')
    expect([...checks].map((c) => c.textContent)).toEqual([
      'This key can read the instance settings, which the console does not use.',
      expect.stringMatching(/^The key accepts any source address\. Restrict it to .* on the instance\.$/),
      'The key never expires. Set an expiry on the instance.',
      'UCM older than 3.5: this key reaches more than its scopes. Update the instance.',
    ])
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('warnings do not: a passing failure leaves the add open', async () => {
    wizard({ 'POST /instances': refusal(502, 'timeout', { params: { seconds: 5 } }) })
    await toKey()
    await add()
    expect(await screen.findByText('The instance did not answer within 5 s.')).toBeInTheDocument()
    expect(button('Add the instance')).toBeEnabled()
  })
})
