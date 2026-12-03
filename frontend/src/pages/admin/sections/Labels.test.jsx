import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import Labels from './Labels.jsx'
import { fakeApi, needsCode, ok, refuse } from '../testing.js'
import { renderWithSession } from '../../../test-utils.jsx'

afterEach(() => vi.unstubAllGlobals())

const SAM = { id: 2, username: 'sortega', role: 'fleet_operator', scope: { kind: 'labels', values: ['env:production'] } }
const LEE = { id: 3, username: 'lpark', role: 'fleet_viewer', scope: { kind: 'labels', values: ['env:production', 'env:staging'] } }

function server() {
  let labels = [
    { name: 'env:lab', instance_count: 1, in_use: false },
    { name: 'env:production', instance_count: 8, in_use: true },
  ]
  return fakeApi((c) => {
    if (c.method === 'GET' && c.path === '/labels') return ok({ labels })
    if (c.method === 'GET' && c.path === '/operators') return ok([SAM, LEE])
    if (c.method === 'PATCH' && c.path === '/labels/env:lab') {
      labels = labels.map((l) => (l.name === 'env:lab' ? { ...l, name: c.body.name } : l))
      return needsCode(c) || ok({ name: c.body.name })
    }
    if (c.method === 'DELETE') return refuse(409, 'label_in_use')
    return null
  })
}

describe('Labels', () => {
  it('rename', async () => {
    const api = server()
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Labels />, { path: '/admin/labels' })
    const row = (await screen.findByText('env:lab')).closest('tr')
    expect(within(row).getAllByRole('cell').map((c) => c.textContent).slice(1, 3)).toEqual(['1', '0'])
    expect(within(screen.getByText('env:production').closest('tr')).getAllByRole('cell').map((c) => c.textContent).slice(1, 3)).toEqual(['8', '2'])

    fireEvent.click(within(row).getByRole('button', { name: 'Rename env:lab' }))
    const dialog = screen.getByRole('dialog', { name: 'Rename' })
    fireEvent.change(within(dialog).getByLabelText('Label'), { target: { value: 'env:testing' } })
    expect(api.writes()).toEqual([])
    fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Rename' }))
    expect(await screen.findByText('env:testing')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(api.writes()).toMatchObject([{ method: 'PATCH', path: '/labels/env:lab', body: { name: 'env:testing' }, headers: { 'X-Fresh-Code': '123456' } }])
    expect(api.calls.find((c) => c.method === 'PATCH').query.scope).toBeUndefined()
  })

  it('delete in use is refused with its reason', async () => {
    const api = server()
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Labels />, { path: '/admin/labels' })
    await screen.findByText('env:production')
    fireEvent.click(screen.getByRole('button', { name: 'Delete env:production' }))
    expect(screen.getByRole('alert')).toHaveTextContent('This label scopes 2 operators: change their scope first.')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(api.writes()).toEqual([])

    // a label the page took for unused: the server's refusal gives the same reason
    fireEvent.click(screen.getByRole('button', { name: 'Delete env:lab' }))
    const dialog = screen.getByRole('dialog', { name: 'Delete' })
    fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(screen.getByRole('alert')).toHaveTextContent('This label scopes 0 operators: change their scope first.')
    expect(api.writes()).toMatchObject([{ method: 'DELETE', path: '/labels/env:lab', headers: { 'X-Fresh-Code': '123456' } }])
  })

  it.each([
    ['label_exists', 'A label of this name exists already.'],
    ['invalid_label', 'A label is key:value or one word: letters, digits, dot, dash or underscore, at most 64 characters.'],
    ['some_new_code', 'The console refused this change (some_new_code).'],
  ])('a refused rename says %s in the interface language', async (code, text) => {
    const api = fakeApi((c) => {
      if (c.method === 'GET' && c.path === '/labels') return ok({ labels: [{ name: 'env:lab', instance_count: 1, in_use: false }] })
      if (c.method === 'GET' && c.path === '/operators') return ok([])
      if (c.method === 'PATCH') return needsCode(c) || refuse(409, code, 'Server words.')
      return null
    })
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Labels />, { path: '/admin/labels' })
    fireEvent.click(await screen.findByRole('button', { name: 'Rename env:lab' }))
    const dialog = screen.getByRole('dialog', { name: 'Rename' })
    fireEvent.change(within(dialog).getByLabelText('Label'), { target: { value: 'env:other' } })
    fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Rename' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(text)
    expect(screen.queryByText(/Server words/)).toBeNull()
  })

  it('a rename says before the code what it would widen or refuse', async () => {
    const api = server()
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Labels />, { path: '/admin/labels' })
    fireEvent.click(await screen.findByRole('button', { name: 'Rename env:lab' }))
    const dialog = screen.getByRole('dialog', { name: 'Rename' })
    const name = within(dialog).getByLabelText('Label')

    // an existing label: the server refuses, labels are not merged
    fireEvent.change(name, { target: { value: ' ENV:Production ' } })
    expect(within(dialog).getByText('The label env:production exists already: two labels are not merged. Choose another name.')).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Rename' })).toBeDisabled()
    fireEvent.change(within(dialog).getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.submit(dialog.querySelector('form'))

    // a name some scopes already hold: those scopes reach the label's instances once renamed
    fireEvent.change(name, { target: { value: 'env:staging' } })
    expect(within(dialog).queryByText(/exists already/)).toBeNull()
    expect(within(dialog).getByText('These operators’ scopes name env:staging and will reach the instances of env:lab: lpark.')).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Rename' })).toBeEnabled()
    fireEvent.change(name, { target: { value: 'env:testing' } })
    expect(within(dialog).queryByText(/will reach the instances/)).toBeNull()
    expect(api.writes()).toEqual([])
  })
})

