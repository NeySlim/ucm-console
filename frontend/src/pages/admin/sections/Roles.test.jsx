import { screen, within } from '@testing-library/react'
import Roles from './Roles.jsx'
// the sections whose tabs carry a count register themselves on import
import './Operators.jsx'
import './Labels.jsx'
import { fakeApi, ok } from '../testing.js'
import { renderWithSession } from '../../../test-utils.jsx'

afterEach(() => vi.unstubAllGlobals())

const allowed = (a, o, v) => ({ console_admin: a, fleet_operator: o, fleet_viewer: v })
// GET /api/v1/roles as rbac/matrix.py serves it
const ROLES = {
  roles: [],
  actions: [
    { action: 'fleet.read', phase: 1, allowed: allowed('yes', 'in_scope', 'in_scope') },
    { action: 'instance.open', phase: 1, allowed: allowed('yes', 'in_scope', 'in_scope') },
    { action: 'instances.manage', phase: 1, allowed: allowed('yes', 'no', 'no') },
    { action: 'instances.trust', phase: 1, allowed: allowed('yes', 'no', 'no') },
    { action: 'instances.operate', phase: 2, allowed: allowed('yes', 'in_scope', 'no') },
    { action: 'console.administer', phase: 1, allowed: allowed('yes', 'no', 'no') },
    { action: 'fleet.export', phase: 1, allowed: allowed('yes', 'in_scope', 'in_scope') },
    { action: 'alerts.acknowledge', phase: 1, allowed: allowed('yes', 'in_scope', 'no') },
    { action: 'audit.read', phase: 1, allowed: allowed('yes', 'no', 'no') },
  ],
}

describe('Roles', () => {
  it('matrix shows the MVP actions', async () => {
    vi.stubGlobal('fetch', fakeApi((c) => (c.path === '/roles' ? ok(ROLES) : null)).fetch)
    renderWithSession(<Roles />, { path: '/admin/roles' })
    const table = await screen.findByRole('table', { name: 'What each role may do' })
    // a cell's answer; the role name beside it (shown on a phone only) is hidden from assistive technologies
    const rows = within(table).getAllByRole('row').map((r) => [...r.querySelectorAll('th, td')].map((c) => (c.querySelector('.role-cell') ?? c).textContent))
    expect(table.querySelector('td .role-of')).toHaveAttribute('aria-hidden', 'true')
    expect(rows).toEqual([
      ['Action', 'Console administrator', 'Fleet operator', 'Fleet viewer'],
      ['Read the fleet and the state of an instance', 'Allowed', 'In its scope', 'In its scope'],
      ['Open the interface of an instance', 'Allowed', 'In its scope', 'In its scope'],
      ['Add, edit or remove an instance', 'Allowed', 'Refused', 'Refused'],
      ['Trust a new certificate or identity', 'Allowed', 'Refused', 'Refused'],
      ['Manage operators, labels and settings', 'Allowed', 'Refused', 'Refused'],
      ['Export the fleet list', 'Allowed', 'In its scope', 'In its scope'],
      ['Acknowledge an alert', 'Allowed', 'In its scope', 'Refused'],
      ['Read the audit log', 'Allowed', 'Refused', 'Refused'],
    ])
    expect(screen.queryByText(/Update, back up, restart/)).toBeNull()
    expect(screen.getByText('Three fixed roles. A scope limits what an operator sees and acts on; a request outside it is refused.')).toBeInTheDocument()
    expect(screen.getByText('Reads the state of the instances of its scope.')).toBeInTheDocument()
    // read only: nothing on this page writes
    expect(screen.queryByRole('button', { name: /save|edit|delete/i })).toBeNull()
  })

  it('the tabs count the operators and the labels, as the specification draws them', async () => {
    vi.stubGlobal('fetch', fakeApi((c) => {
      if (c.path === '/roles') return ok(ROLES)
      if (c.path === '/operators') return ok([{ id: 1 }, { id: 2 }, { id: 3 }])
      if (c.path === '/labels') return ok({ labels: [{ name: 'env:production' }, { name: 'client:a' }] })
      return null
    }).fetch)
    renderWithSession(<Roles />, { path: '/admin/roles' })
    const tabs = screen.getByRole('navigation', { name: 'Administration sections' })
    expect(await within(tabs).findByRole('link', { name: 'Operators 3' })).toHaveAttribute('href', '/admin/operators')
    expect(await within(tabs).findByRole('link', { name: 'Labels 2' })).toBeInTheDocument()
    expect(within(tabs).getByRole('link', { name: 'Roles and scopes' })).toBeInTheDocument()
  })
})
