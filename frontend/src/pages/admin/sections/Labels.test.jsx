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
})
