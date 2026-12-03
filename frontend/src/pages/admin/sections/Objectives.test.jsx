import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import Objectives from './Objectives.jsx'
import { fakeApi, needsCode, ok, refuse } from '../testing.js'
import { renderWithSession } from '../../../test-utils.jsx'

afterEach(() => vi.unstubAllGlobals())

const TABLE = { default_hours: 168, objectives: [{ label: 'client:a', backup_max_age_hours: 12 }, { label: 'env:production', backup_max_age_hours: 24 }] }
const PREVIEW = { count: 2, instances: [{ instance_id: 2, name: 'Issuing EU', before: 'ok', after: 'watch' }, { instance_id: 3, name: 'Root authority', before: 'ok', after: 'watch' }] }

function server() {
  let table = TABLE
  return fakeApi((c) => {
    if (c.method === 'GET' && c.path === '/objectives') return ok(table)
    if (c.method === 'GET' && c.path === '/labels') return ok({ labels: [{ name: 'env:production' }, { name: 'env:lab' }, { name: 'client:a' }] })
    if (c.method === 'POST' && c.path === '/objectives/preview') return ok(PREVIEW)
    if (c.method === 'PUT' && c.path === '/objectives') {
      const refused = needsCode(c)
      if (refused) return refused
      table = c.body
      return ok(table)
    }
    return null
  })
}

const rowOf = (label) => screen.getByText(label, { selector: '.chip b, .muted' }).closest('tr')
const hours = (name) => screen.getByRole('spinbutton', { name: `Newest archive no older than: ${name}` })

async function lowerProduction(api) {
  vi.stubGlobal('fetch', api.fetch)
  renderWithSession(<Objectives />, { path: '/admin/objectives' })
  await screen.findByRole('heading', { level: 2, name: 'Backup objectives' })
  expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
  fireEvent.change(hours('env:production'), { target: { value: '6' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  return screen.findByRole('dialog', { name: 'Backup objectives' })
}

describe('Objectives', () => {
  it('lists objectives and the default', async () => {
    vi.stubGlobal('fetch', server().fetch)
    renderWithSession(<Objectives />, { path: '/admin/objectives' })
    expect(await screen.findByText('An instance is compared with the strictest objective among its labels.')).toBeInTheDocument()
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Label', 'Newest archive no older than', 'Remove'])
    expect(hours('client:a')).toHaveValue(12)
    expect(within(rowOf('client:a')).getByText('12 h')).toBeInTheDocument()
    expect(hours('env:production')).toHaveValue(24)
    expect(hours('Default, for instances without an objective')).toHaveValue(168)
    expect(within(rowOf('Default, for instances without an objective')).getByText('7 d')).toBeInTheDocument()
    expect(within(rowOf('Default, for instances without an objective')).queryByRole('button')).toBeNull()
    expect(screen.getAllByRole('row')).toHaveLength(4)
  })

  it('asks for a code before saving', async () => {
    const api = server()
    const dialog = await lowerProduction(api)
    expect(api.writes().map((c) => c.method)).toEqual(['POST'])
    expect(api.writes()[0].body).toEqual({ default_hours: 168, objectives: [{ label: 'client:a', backup_max_age_hours: 12 }, { label: 'env:production', backup_max_age_hours: 6 }] })
    fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    const put = api.writes().find((c) => c.method === 'PUT')
    expect(put).toMatchObject({ path: '/objectives', headers: { 'X-Fresh-Code': '123456' }, body: api.writes()[0].body })
    expect(put.query.scope).toBeUndefined()
    await waitFor(() => expect(hours('env:production')).toHaveValue(6))
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
  })

  it('shows how many instances change verdict', async () => {
    const api = server()
    const dialog = await lowerProduction(api)
    const concerned = within(dialog).getByRole('status')
    expect(concerned).toHaveTextContent('Instances concerned 2')
    expect(within(concerned).getAllByText(/Issuing EU|Root authority/)).toHaveLength(2)
    // closing without a code writes nothing
    fireEvent.click(within(dialog).getByRole('button', { name: 'Close' }))
    expect(api.writes().filter((c) => c.method === 'PUT')).toEqual([])
  })

  it('adds and removes objectives, each change saved with a code', async () => {
    const api = server()
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Objectives />, { path: '/admin/objectives' })
    await screen.findByRole('heading', { level: 2, name: 'Backup objectives' })
    fireEvent.click(screen.getByRole('button', { name: 'Remove client:a' }))
    fireEvent.click(screen.getByRole('button', { name: 'Add an objective' }))
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
    expect(screen.getByText(/Each label is named once/)).toBeInTheDocument()
    fireEvent.change(screen.getByRole('combobox', { name: 'Label' }), { target: { value: ' ENV:Lab ' } })
    fireEvent.change(hours('ENV:Lab'), { target: { value: '48' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    const dialog = await screen.findByRole('dialog', { name: 'Backup objectives' })
    expect(api.writes()[0].body).toEqual({ default_hours: 168, objectives: [{ label: 'env:production', backup_max_age_hours: 24 }, { label: 'env:lab', backup_max_age_hours: 48 }] })
    fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: '654321' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(api.writes().filter((c) => c.method === 'PUT')).toHaveLength(1)
  })

  it('a refused table says why in the interface language', async () => {
    const api = fakeApi((c) => {
      if (c.method === 'GET' && c.path === '/objectives') return ok(TABLE)
      if (c.method === 'GET' && c.path === '/labels') return ok({ labels: [] })
      if (c.method === 'POST') return refuse(400, 'invalid_label', 'Server words.')
      return null
    })
    await lowerProduction(api).catch(() => null)
    expect(await screen.findByRole('alert')).toHaveTextContent('A label is key:value or one word')
    expect(screen.queryByText(/Server words/)).toBeNull()
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})
