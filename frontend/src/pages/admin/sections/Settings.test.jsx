import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import Settings from './Settings.jsx'
import { fakeApi, needsCode, ok, refuse } from '../testing.js'
import { renderWithSession } from '../../../test-utils.jsx'

afterEach(() => vi.unstubAllGlobals())

const STORED = { 'access.allowed_networks': [], 'session.idle_minutes': 30, 'sign_in.lockout_threshold': 5, 'sign_in.lockout_minutes': 15 }

function server() {
  let values = { ...STORED }
  return fakeApi((c) => {
    if (c.path === '/settings' && c.method === 'GET') return ok(values)
    if (c.path === '/settings/about') return ok({ key_source: 'file' })
    if (c.path === '/account/sessions') return ok([{ id: 'a', address: '192.0.2.10', current: true }, { id: 'b', address: '203.0.113.9', current: false }])
    if (c.path === '/settings' && c.method === 'PUT') {
      const refused = needsCode(c)
      if (refused) return refused
      values = { ...values, ...c.body }
      return ok(values)
    }
    return null
  })
}

async function open() {
  const api = server()
  vi.stubGlobal('fetch', api.fetch)
  renderWithSession(<Settings />, { path: '/admin/settings' })
  await screen.findByLabelText('Allowed networks')
  return api
}

describe('Console settings', () => {
  it('access list that excludes the caller is refused', async () => {
    const api = await open()
    const list = screen.getByLabelText('Allowed networks')
    const save = screen.getByRole('button', { name: 'Save' })
    fireEvent.change(list, { target: { value: '198.51.100.0/24\n2001:db8::/32' } })
    expect(screen.getByText('Your address 192.0.2.10 must stay in the list.')).toBeInTheDocument()
    expect(save).toBeDisabled()
    fireEvent.click(save)
    expect(screen.queryByRole('dialog')).toBeNull()

    fireEvent.change(list, { target: { value: '198.51.100.0/24\n192.0.2.0/28' } })
    expect(screen.queryByText(/must stay in the list/)).toBeNull()
    expect(save).toBeEnabled()
    fireEvent.click(save)
    const dialog = screen.getByRole('dialog', { name: 'Confirm with your second factor' })
    fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Confirm' }))
    expect(await screen.findByText('Settings saved.')).toBeInTheDocument()
    expect(api.writes()).toMatchObject([{ method: 'PUT', path: '/settings', body: { 'access.allowed_networks': ['198.51.100.0/24', '192.0.2.0/28'] }, headers: { 'X-Fresh-Code': '123456' } }])
    await waitFor(() => expect(save).toBeDisabled())
  })

  it('no change disables save', async () => {
    const api = await open()
    expect(screen.getByText('No pending change.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Discard the changes' })).toBeNull()
    expect(screen.getByText('Loaded from the key file, outside the database')).toBeInTheDocument()
    // a setting this page does not show is never sent
    expect(screen.queryByDisplayValue('15')).toBeNull()

    const idle = screen.getByLabelText('Sign out after inactivity')
    fireEvent.change(idle, { target: { value: '45' } })
    expect(screen.queryByText('No pending change.')).toBeNull()
    expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled()
    fireEvent.change(idle, { target: { value: '30' } })
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
    fireEvent.change(idle, { target: { value: '45' } })
    fireEvent.click(screen.getByRole('button', { name: 'Discard the changes' }))
    expect(idle).toHaveValue('30')
    expect(screen.getByText('No pending change.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
    expect(api.writes()).toEqual([])
  })

  it('the console address is a setting of the page', async () => {
    const api = fakeApi((c) => {
      if (c.path === '/settings' && c.method === 'GET') return ok({ ...STORED, 'console.address': '' })
      if (c.path === '/settings/about') return ok({ key_source: 'file' })
      if (c.path === '/account/sessions') return ok([])
      if (c.path === '/settings' && c.method === 'PUT') return needsCode(c) || ok({ ...STORED, ...c.body })
      return null
    })
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Settings />, { path: '/admin/settings' })
    const address = await screen.findByLabelText('Console address seen by instances')
    expect(address).toHaveValue('')
    expect(screen.getByText('One IP address, shown in the add wizard to restrict keys to it.')).toBeInTheDocument()
    // the spaces around a pasted address are not part of it
    fireEvent.change(address, { target: { value: '  198.51.100.20 ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    const dialog = screen.getByRole('dialog', { name: 'Confirm with your second factor' })
    fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Confirm' }))
    expect(await screen.findByText('Settings saved.')).toBeInTheDocument()
    expect(api.writes()).toMatchObject([{ method: 'PUT', path: '/settings', body: { 'console.address': '198.51.100.20' } }])
  })

  it('collector settings use the keys the server defines', async () => {
    const api = fakeApi((c) => {
      if (c.path === '/settings' && c.method === 'GET') return ok({ ...STORED, 'collector.period_seconds': 60, 'collector.retention_days': 30 })
      if (c.path === '/settings/about') return ok({ key_source: 'file' })
      if (c.path === '/account/sessions') return ok([])
      if (c.path === '/settings' && c.method === 'PUT') return needsCode(c) || ok({ ...STORED, ...c.body })
      return null
    })
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Settings />, { path: '/admin/settings' })
    const period = await screen.findByLabelText('Poll every')
    expect(period).toHaveValue('60')
    expect(screen.getByLabelText('Keep state history for')).toHaveValue('30')
    expect(screen.queryByText('Instances read at once')).toBeNull()
    fireEvent.change(period, { target: { value: '120' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    const dialog = screen.getByRole('dialog', { name: 'Confirm with your second factor' })
    fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Confirm' }))
    expect(await screen.findByText('Settings saved.')).toBeInTheDocument()
    expect(api.writes()).toMatchObject([{ method: 'PUT', path: '/settings', body: { 'collector.period_seconds': 120 } }])
  })

  it('a refused value is said in the interface language', async () => {
    const api = fakeApi((c) => {
      if (c.path === '/settings' && c.method === 'GET') return ok(STORED)
      if (c.path === '/settings/about') return ok({ key_source: 'file' })
      if (c.path === '/account/sessions') return ok([])
      if (c.path === '/settings' && c.method === 'PUT') return needsCode(c) || refuse(400, 'invalid_setting', 'session.idle_minutes: value out of type or bounds')
      return null
    })
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Settings />, { path: '/admin/settings' })
    fireEvent.change(await screen.findByLabelText('Sign out after inactivity'), { target: { value: '1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    const dialog = screen.getByRole('dialog', { name: 'Confirm with your second factor' })
    fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Confirm' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('A value is outside what this setting accepts. Nothing was saved.')
    expect(screen.queryByText(/out of type or bounds/)).toBeNull()
  })
})
