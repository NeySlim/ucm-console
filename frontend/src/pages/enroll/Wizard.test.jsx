import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import AddInstance from './Wizard.jsx'
import { ToastProvider } from '../../components/Toast.jsx'
import { setCsrfToken } from '../../api/client.js'
import { CERTIFICATE, INSTANCE, KEY, server } from './testing.js'

afterEach(() => vi.unstubAllGlobals())

const ADDED = { ...INSTANCE, warnings: [{ code: 'key_no_network' }] }

function open(routes = {}) {
  const fetch = server({
    'GET /settings': [200, { data: { 'console.address': '198.51.100.20' } }],
    'POST /instances/probe': (call) => [200, { data: { url: call.body.url, certificate: CERTIFICATE } }],
    'POST /instances': [201, { data: ADDED }],
    ...routes,
  })
  vi.stubGlobal('fetch', fetch)
  setCsrfToken('csrf')
  const onClose = vi.fn()
  const view = render(
    <ToastProvider>
      <AddInstance onClose={onClose} />
    </ToastProvider>,
  )
  return { fetch, onClose, view }
}

const dialog = () => screen.getByRole('dialog', { name: 'Add an instance' })
const button = (name) => within(dialog()).getByRole('button', { name })

async function connect(url = 'https://pki2.branch.example.net') {
  fireEvent.change(screen.getByLabelText('Address'), { target: { value: url } })
  fireEvent.click(button('Connect'))
  await screen.findByText('Certificate fingerprint (SHA-256)')
}

async function toKey() {
  await connect()
  fireEvent.click(screen.getByLabelText('I compared the fingerprint with the instance’s and they match'))
  fireEvent.click(button('Next'))
  return screen.getByLabelText('API key')
}

describe('Add wizard', () => {
  it('step 3 is unreachable before the fingerprint is confirmed', async () => {
    const { fetch } = open()
    expect(screen.getByText('Step 1 of 3')).toBeInTheDocument()
    expect(await screen.findByText(/Restrict it to the console’s address 198\.51\.100\.20/)).toBeInTheDocument()
    expect(screen.queryByLabelText('API key')).toBeNull()
    await connect()
    // the probe carries the address only: no key exists yet
    expect(fetch.calls.find((c) => c.path === '/instances/probe').body).toEqual({ url: 'https://pki2.branch.example.net' })
    expect(screen.getByText('Step 2 of 3')).toBeInTheDocument()
    expect(screen.getByText('A7:3D:0E:11:'.repeat(8).slice(0, -1))).toBeInTheDocument()
    const confirm = screen.getByLabelText('I compared the fingerprint with the instance’s and they match')
    expect(confirm).not.toBeChecked()
    expect(button('Next')).toBeDisabled()
    // neither the button nor the form's submission go past the certificate
    fireEvent.click(button('Next'))
    fireEvent.submit(dialog().querySelector('form'))
    expect(screen.queryByLabelText('API key')).toBeNull()
    expect(screen.getByText('Step 2 of 3')).toBeInTheDocument()

    fireEvent.click(confirm)
    expect(button('Next')).toBeEnabled()
    fireEvent.click(button('Next'))
    expect(screen.getByText('Step 3 of 3')).toBeInTheDocument()
    expect(screen.getByLabelText('API key')).toBeInTheDocument()
  })

  it('changing the address drops the confirmation', async () => {
    open()
    await toKey()
    fireEvent.click(button('Back'))
    expect(screen.getByLabelText('I compared the fingerprint with the instance’s and they match')).toBeChecked()
    fireEvent.click(button('Back'))
    fireEvent.change(screen.getByLabelText('Address'), { target: { value: 'https://pki3.branch.example.net' } })
    fireEvent.click(button('Connect'))
    await screen.findByText('Certificate fingerprint (SHA-256)')
    expect(screen.getByLabelText('I compared the fingerprint with the instance’s and they match')).not.toBeChecked()
    expect(button('Next')).toBeDisabled()
  })

  it('key field is cleared on leave', async () => {
    const { fetch, view } = open()
    let field = await toKey()
    expect(field).toHaveAttribute('type', 'password')
    expect(field).toHaveAttribute('autocomplete', 'new-password')
    fireEvent.change(field, { target: { value: KEY } })
    fireEvent.click(button('Back'))
    fireEvent.click(button('Next'))
    field = screen.getByLabelText('API key')
    expect(field).toHaveValue('')

    fireEvent.change(field, { target: { value: KEY } })
    fireEvent.change(screen.getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(button('Add the instance'))
    expect(await screen.findByText('The console read the state and the key of the instance.')).toBeInTheDocument()
    const add = fetch.calls.find((c) => c.method === 'POST' && c.path === '/instances')
    expect(add.body.api_key).toBe(KEY)
    expect(add.headers['X-Fresh-Code']).toBe('123456')
    // after the add the key is nowhere in the page, nor in the address or the browser's storages
    expect(screen.queryByLabelText('API key')).toBeNull()
    expect(document.body.innerHTML).not.toContain(KEY)
    expect(window.location.href).not.toContain(KEY)
    expect(JSON.stringify({ ...window.localStorage })).not.toContain(KEY)
    expect(JSON.stringify({ ...window.sessionStorage })).not.toContain(KEY)
    view.unmount()
  })

  it('pinned key is the first choice', async () => {
    open()
    await connect()
    const radios = within(dialog()).getAllByRole('radio')
    expect(radios.map((r) => r.closest('label').textContent)).toEqual([
      expect.stringMatching(/^Pinned key/),
      expect.stringMatching(/^Provided CA/),
      expect.stringMatching(/^System CAs/),
    ])
    expect(radios[0]).toBeChecked()
    // the system CAs do not trust this certificate: they are not offered
    expect(radios[2]).toBeDisabled()
    fireEvent.click(radios[1])
    expect(screen.getByLabelText('CA certificate (PEM)')).toBeInTheDocument()
  })

  it('sends what was confirmed and closes on the last step', async () => {
    const { fetch, onClose } = open()
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Branch office 2' } })
    fireEvent.change(screen.getByLabelText('Labels'), { target: { value: 'Production, branch, production' } })
    const field = await toKey()
    fireEvent.change(field, { target: { value: KEY } })
    fireEvent.change(screen.getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(button('Add the instance'))
    expect(await screen.findByText('Branch office 2 was added. Its first poll is under way.')).toBeInTheDocument()
    const add = fetch.calls.find((c) => c.method === 'POST' && c.path === '/instances')
    expect(add.body).toEqual({
      name: 'Branch office 2',
      url: 'https://pki2.branch.example.net',
      api_key: KEY,
      trust: { mode: 'pin' },
      fingerprint: CERTIFICATE.fingerprint,
      labels: ['production', 'branch'],
    })
    expect(screen.getByText('UCM 3.5, Single node, instance ID 4e81aa00c07a')).toBeInTheDocument()
    expect(screen.getByText('Scopes: read:instance')).toBeInTheDocument()
    fireEvent.click(button('Close the window'))
    await waitFor(() => expect(onClose).toHaveBeenCalled())
  })

  it('checks the address and the key before sending them', async () => {
    const { fetch } = open()
    fireEvent.click(button('Connect'))
    expect(screen.getByText('Enter the address of the instance.')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Address'), { target: { value: 'http://pki2.branch.example.net' } })
    fireEvent.click(button('Connect'))
    expect(screen.getByText('The address must start with https://.')).toBeInTheDocument()
    expect(fetch.calls.some((c) => c.path === '/instances/probe')).toBe(false)
    const field = await toKey()
    fireEvent.click(button('Add the instance'))
    expect(screen.getByText('Paste the API key.')).toBeInTheDocument()
    fireEvent.change(field, { target: { value: 'not-a-key' } })
    fireEvent.click(button('Add the instance'))
    expect(screen.getByText('This is not a UCM API key: it must start with ucm_ak_.')).toBeInTheDocument()
    expect(fetch.calls.some((c) => c.method === 'POST' && c.path === '/instances')).toBe(false)
  })

  it('a certificate changed before the add goes back to its comparison without the key', async () => {
    const other = { ...CERTIFICATE, fingerprint: 'ff'.repeat(32) }
    open({ 'POST /instances': [409, { error: { code: 'fingerprintMismatch', message: 'Other.', certificate: other } }] })
    const field = await toKey()
    fireEvent.change(field, { target: { value: KEY } })
    fireEvent.change(screen.getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(button('Add the instance'))
    expect(await screen.findByText(/The instance now presents another certificate/)).toBeInTheDocument()
    expect(screen.getByText('Step 2 of 3')).toBeInTheDocument()
    expect(screen.getByText('FF:'.repeat(32).slice(0, -1))).toBeInTheDocument()
    expect(screen.getByLabelText('I compared the fingerprint with the instance’s and they match')).not.toBeChecked()
    expect(button('Next')).toBeDisabled()
  })

  it('a refused code keeps the step and empties the code', async () => {
    open({ 'POST /instances': [403, { error: { code: 'fresh_code_required', message: 'Code.' } }] })
    const field = await toKey()
    fireEvent.change(field, { target: { value: KEY } })
    fireEvent.change(screen.getByLabelText('Verification code'), { target: { value: '000000' } })
    fireEvent.click(button('Add the instance'))
    expect(await screen.findByText('Incorrect code. Nothing was changed.')).toBeInTheDocument()
    expect(screen.getByLabelText('Verification code')).toHaveValue('')
    expect(screen.getByLabelText('API key')).toHaveValue(KEY)
  })

  it('without a console address the advice names no address, never the page host', async () => {
    const { fetch } = open({ 'GET /settings': [200, { data: { 'console.address': '' } }] })
    await waitFor(() => expect(fetch.calls.some((c) => c.path === '/settings')).toBe(true))
    const howTo = 'On the instance, open My account, API keys, and create a key with read:instance alone, or with the Instance management (fleet console) preset if the console starts backups and updates. Restrict it to the console’s address and give it an expiry.'
    expect((await screen.findByText(howTo)).textContent).toBe(howTo)
    expect(screen.queryByText(new RegExp(window.location.hostname || 'localhost'))).toBeNull()
    const field = await toKey()
    fireEvent.change(field, { target: { value: KEY } })
    fireEvent.change(screen.getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(button('Add the instance'))
    const warn = 'The key accepts any source address. Restrict it to the console’s address on the instance.'
    expect((await screen.findByText(warn)).textContent).toBe(warn)
  })

  it('the address cannot change under a probe, and a stale answer is dropped', async () => {
    const { fetch } = open()
    let release
    const gate = new Promise((resolve) => {
      release = resolve
    })
    vi.stubGlobal('fetch', async (url, init) => {
      if (String(url).endsWith('/instances/probe')) await gate
      return fetch(url, init)
    })
    const address = screen.getByLabelText('Address')
    fireEvent.change(address, { target: { value: 'https://pki2.branch.example.net' } })
    fireEvent.click(button('Connect'))
    await waitFor(() => expect(address).toHaveAttribute('readonly'))
    // a change that still gets through: the answer for the old address is not shown as this one's
    fireEvent.change(address, { target: { value: 'https://pki9.branch.example.net' } })
    release()
    await waitFor(() => expect(address).not.toHaveAttribute('readonly'))
    expect(screen.getByText('Step 1 of 3')).toBeInTheDocument()
    expect(screen.queryByText('Certificate fingerprint (SHA-256)')).toBeNull()
  })
})

