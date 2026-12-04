import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import Operators from './Operators.jsx'
import './Labels.jsx'
import { fakeApi, needsCode, ok, refuse } from '../testing.js'
import { renderWithSession } from '../../../test-utils.jsx'

afterEach(() => vi.unstubAllGlobals())

const NOW = Math.floor(Date.now() / 1000)
const DANA = { id: 1, username: 'user-console_admin', display_name: 'Dana Martin', email: '', role: 'console_admin', state: 'active', second_factor_enrolled: true, last_sign_in_at: NOW - 60, locked: false, scope: null, updated_at: 1 }
const SAM = { id: 2, username: 'sortega', display_name: 'Sam Ortega', email: 'sam@example.com', role: 'fleet_operator', state: 'active', second_factor_enrolled: true, last_sign_in_at: NOW - 3600, locked: false, scope: { kind: 'labels', values: ['env:production'] }, updated_at: 1 }
const ARI = { id: 3, username: 'alaine', display_name: 'Ari Laine', email: '', role: 'fleet_viewer', state: 'active', second_factor_enrolled: false, last_sign_in_at: null, locked: false, scope: { kind: 'instances', values: [7] }, updated_at: 1 }

/** The operators routes as the server answers them; every write needs a code. */
function server({ labelsFail = false } = {}) {
  let operators = [DANA, SAM, ARI]
  return fakeApi((c) => {
    if (c.method === 'GET' && c.path === '/operators') return ok(operators)
    if (labelsFail && c.method === 'GET' && c.path === '/labels') return refuse(500, 'internal')
    if (c.method === 'GET' && c.path === '/labels') return ok({ labels: [{ name: 'env:lab', instance_count: 1, in_use: false }, { name: 'env:production', instance_count: 2, in_use: true }] })
    if (c.method === 'GET' && c.path === '/instances') return ok({ instances: [{ id: 7, name: 'Lab cluster' }], total: 1 })
    if (c.method === 'POST' && c.path === '/operators') {
      const refused = needsCode(c)
      if (refused) return refused
      const made = { ...ARI, id: 9, username: c.body.username, display_name: c.body.username, role: c.body.role, scope: c.body.scope ?? null }
      operators = [...operators, made]
      return ok({ operator: made, temporary_password: 'Temp-Pass-4821-xyz' }, 201)
    }
    if (c.method !== 'GET') return needsCode(c) || (c.path.endsWith('/reset-password') ? ok({ operator: SAM, temporary_password: 'Reset-Pass-77' }) : ok(SAM))
    return null
  })
}

async function open(options) {
  const api = server(options)
  vi.stubGlobal('fetch', api.fetch)
  renderWithSession(<Operators />, { path: '/admin/operators' })
  await screen.findByRole('button', { name: 'Sam Ortega' })
  return api
}

/** Types a code in the step-up dialog named after the action, and confirms. */
async function confirmWithCode(name, code = '123456') {
  const dialog = screen.getByRole('dialog', { name })
  expect(within(dialog).getByText('This change needs a fresh code from your authenticator app.')).toBeInTheDocument()
  fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: code } })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Confirm' }))
  await waitFor(() => expect(screen.queryByRole('dialog', { name })).toBeNull())
}

describe('Operators', () => {
  it('lists operators with their role, scope, second factor and state', async () => {
    await open()
    expect(screen.getByText('3 operators')).toBeInTheDocument()
    const rows = screen.getAllByRole('row')
    expect(within(rows[1]).getByText('(you)')).toBeInTheDocument()
    expect(within(rows[1]).getByText('All instances')).toBeInTheDocument()
    expect(within(rows[2]).getByText('env:production')).toBeInTheDocument()
    expect(within(rows[3]).getByText('Lab cluster')).toBeInTheDocument()
    expect(within(rows[3]).getByText('Pending')).toBeInTheDocument()
    expect(within(rows[3]).getByText('Never')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Name, username, e-mail…'), { target: { value: 'nobody' } })
    expect(screen.getByText('No operator matches')).toBeInTheDocument()
    expect(screen.getByText('0 of 3 operators')).toBeInTheDocument()
  })

  it('labels not read: their tab carries no count, never zero', async () => {
    await open({ labelsFail: true })
    const tab = screen.getByRole('link', { name: /^Labels/ })
    expect(tab.querySelector('.cnt')).toBeNull()
    expect(screen.getByRole('link', { name: /^Operators/ }).querySelector('.cnt')).toHaveTextContent('3')
  })

  it('create shows the temporary password once', async () => {
    const api = await open()
    fireEvent.click(screen.getByRole('button', { name: 'Create an operator' }))
    const dialog = screen.getByRole('dialog', { name: 'Create an operator' })
    fireEvent.change(within(dialog).getByLabelText(/^Username/), { target: { value: 'lpark' } })
    expect(within(dialog).getByText('Reads the state of the instances of its scope.')).toBeInTheDocument()
    fireEvent.click(within(dialog).getByLabelText('env:lab'))
    fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: '654321' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Create the operator' }))

    const shown = await screen.findByRole('dialog', { name: 'Temporary password' })
    expect(within(shown).getByText('Temp-Pass-4821-xyz')).toBeInTheDocument()
    expect(within(shown).getByText('Shown once. The operator changes it and sets up a second factor at first sign-in.')).toBeInTheDocument()
    const post = api.writes().find((c) => c.path === '/operators')
    expect(post.body).toEqual({ username: 'lpark', email: '', role: 'fleet_viewer', scope: { kind: 'labels', values: ['env:lab'] } })
    expect(post.headers['X-Fresh-Code']).toBe('654321')
    expect(post.query.scope).toBeUndefined()

    fireEvent.click(within(shown).getAllByRole('button', { name: 'Close' }).at(-1))
    await screen.findByRole('button', { name: 'lpark' })
    expect(screen.queryByText('Temp-Pass-4821-xyz')).toBeNull()
    expect(document.body.innerHTML).not.toContain('Temp-Pass-4821-xyz')
  })

  it('scope by labels needs at least one label', async () => {
    const api = await open()
    fireEvent.click(screen.getByRole('button', { name: 'Create an operator' }))
    const dialog = screen.getByRole('dialog', { name: 'Create an operator' })
    fireEvent.change(within(dialog).getByLabelText(/^Username/), { target: { value: 'lpark' } })
    expect(within(dialog).getByRole('radio', { name: 'Instances with these labels' })).toBeChecked()
    fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: '654321' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Create the operator' }))
    expect(await within(dialog).findByText('Choose at least one label or instance.')).toBeInTheDocument()
    expect(api.writes()).toEqual([])
    // a console administrator has no scope to choose
    fireEvent.click(within(dialog).getByLabelText(/^Console administrator/))
    expect(within(dialog).getByText('A console administrator sees every instance.')).toBeInTheDocument()
    expect(within(dialog).queryByRole('radio', { name: 'Instances with these labels' })).toBeNull()
  })

  it('last admin and self guards are shown', async () => {
    const api = await open()
    fireEvent.click(screen.getByRole('button', { name: /^Dana Martin/ }))
    const panel = screen.getByRole('region', { name: 'Dana Martin' })
    expect(within(panel).getByRole('button', { name: 'Disable' })).toBeDisabled()
    expect(within(panel).getByText('You cannot disable your own account.')).toBeInTheDocument()
    fireEvent.change(within(panel).getByLabelText('Role'), { target: { value: 'fleet_operator' } })
    expect(within(panel).getByText('The last console administrator cannot be disabled or demoted.')).toBeInTheDocument()
    expect(within(panel).getByRole('button', { name: 'Save' })).toBeDisabled()
    expect(api.writes()).toEqual([])

    // the server's refusal reads the same when the guard was not known before sending
    fireEvent.click(screen.getByRole('button', { name: 'Sam Ortega' }))
    const sam = screen.getByRole('region', { name: 'Sam Ortega' })
    expect(within(sam).getByRole('button', { name: 'Disable' })).toBeEnabled()
    vi.stubGlobal('fetch', fakeApi((c) => (c.method === 'GET' ? (c.path === '/operators' ? ok([DANA, SAM]) : ok({ labels: [], instances: [] })) : refuse(409, 'last_admin'))).fetch)
    fireEvent.click(within(sam).getByRole('button', { name: 'Disable' }))
    await confirmWithCode('Disable')
    expect(await screen.findByRole('alert')).toHaveTextContent('The last console administrator cannot be disabled or demoted.')
  })

  it('every write asks for a code', async () => {
    const api = await open()
    fireEvent.click(screen.getByRole('button', { name: 'Sam Ortega' }))
    const panel = () => screen.getByRole('region', { name: 'Sam Ortega' })
    const writes = [
      ['Reset the password', 'POST', '/operators/2/reset-password'],
      ['Reset the second factor', 'POST', '/operators/2/reset-second-factor'],
      ['Close all sessions', 'DELETE', '/operators/2/sessions'],
      ['Disable', 'PATCH', '/operators/2'],
    ]
    let code = 100000
    for (const [name, method, path] of writes) {
      const before = api.writes().length
      fireEvent.click(within(panel()).getByRole('button', { name }))
      expect(api.writes()).toHaveLength(before)
      code += 1
      await confirmWithCode(name, String(code))
      const sent = api.writes().at(-1)
      expect([sent.method, sent.path, sent.headers['X-Fresh-Code']]).toEqual([method, path, String(code)])
      if (name === 'Reset the password') {
        const shown = await screen.findByRole('dialog', { name: 'Temporary password' })
        expect(within(shown).getByText('Reset-Pass-77')).toBeInTheDocument()
        fireEvent.click(within(shown).getAllByRole('button', { name: 'Close' }).at(-1))
      }
      await screen.findByRole('region', { name: 'Sam Ortega' })
    }

    const before = api.writes().length
    fireEvent.change(within(panel()).getByLabelText('Role'), { target: { value: 'fleet_viewer' } })
    fireEvent.click(within(panel()).getAllByRole('button', { name: 'Save' })[0])
    expect(api.writes()).toHaveLength(before)
    await confirmWithCode('Role', '200001')
    expect(api.writes().at(-1)).toMatchObject({ method: 'PATCH', path: '/operators/2', body: { role: 'fleet_viewer' }, headers: { 'X-Fresh-Code': '200001' } })

    await screen.findByRole('region', { name: 'Sam Ortega' })
    fireEvent.click(within(panel()).getByLabelText('env:lab'))
    fireEvent.click(within(panel()).getAllByRole('button', { name: 'Save' })[1])
    await confirmWithCode('Scope', '200002')
    expect(api.writes().at(-1)).toMatchObject({ method: 'PUT', path: '/operators/2/scope', body: { kind: 'labels', values: ['env:production', 'env:lab'] }, headers: { 'X-Fresh-Code': '200002' } })
    expect(api.writes().every((w) => w.headers['X-Fresh-Code'])).toBe(true)
  })

  it('a refusal is said in the interface language, never in the server words', async () => {
    await open()
    fireEvent.click(screen.getByRole('button', { name: 'Sam Ortega' }))
    const sam = screen.getByRole('region', { name: 'Sam Ortega' })
    vi.stubGlobal('fetch', fakeApi((c) => (c.method === 'GET' ? (c.path === '/operators' ? ok([DANA, SAM]) : ok({ labels: [], instances: [] })) : refuse(409, 'some_new_code', 'Server words.'))).fetch)
    fireEvent.click(within(sam).getByRole('button', { name: 'Disable' }))
    await confirmWithCode('Disable')
    expect(await screen.findByRole('alert')).toHaveTextContent('The console refused this change (some_new_code).')
    expect(screen.queryByText(/Server words/)).toBeNull()
  })
})
