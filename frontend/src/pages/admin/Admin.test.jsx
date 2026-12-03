import { screen, within } from '@testing-library/react'
import { Route, Routes } from 'react-router'
import Admin from './index.jsx'
import { OBJECTIVES, findSection, registerSection } from './sections/registry.js'
import { renderWithSession } from '../../test-utils.jsx'

const admin = () =>
  renderWithSession(
    <Routes>
      <Route path="/admin/*" element={<Admin />} />
    </Routes>,
    { path: '/admin' },
  )

const tiles = () => within(screen.getByRole('navigation', { name: 'Administration sections' })).getAllByRole('link')

describe('Administration', () => {
  it('renders the MVP tiles only', () => {
    admin()
    expect(screen.getByRole('heading', { level: 1, name: 'Administration' })).toBeInTheDocument()
    expect(screen.getByText('Operators, roles and the console’s own settings.')).toBeInTheDocument()
    expect(tiles().map((a) => a.getAttribute('href'))).toEqual(['/admin/operators', '/admin/roles', '/admin/labels', '/admin/objectives', '/admin/settings'])
    expect(tiles().map((a) => a.querySelector('b').textContent)).toEqual(['Operators', 'Roles and scopes', 'Labels', 'Objectives and baselines', 'Console settings'])
    expect(screen.getByText('Accounts, second factor, sessions.')).toBeInTheDocument()
    expect(screen.getByText('Who sees and does what, on which labels.')).toBeInTheDocument()
    expect(screen.getByText('Environment, client, site: the keys every view groups by.')).toBeInTheDocument()
    expect(screen.getByText('Polling, retention, access list, its own backup.')).toBeInTheDocument()
    expect(screen.getByText('Backup objective and expected settings, per label.')).toBeInTheDocument()
    for (const absent of ['Alert routing', 'Alert channels', 'Enrollment tokens']) {
      expect(screen.queryByText(absent)).toBeNull()
    }
  })

  it('a tile only when its section is registered', () => {
    const probe = { id: 'probe', order: 45, title: 'admin:admin.objectives', text: 'admin:admin.objectivesText' }
    const remove = registerSection({ ...probe, Component: () => <p>probe section</p> })
    try {
      const { unmount } = admin()
      expect(tiles().map((a) => a.getAttribute('href'))).toContain('/admin/probe')
      unmount()
    } finally {
      remove()
    }
    admin()
    expect(tiles().map((a) => a.getAttribute('href'))).not.toContain('/admin/probe')
    expect(tiles()).toHaveLength(5)
    expect(findSection(OBJECTIVES.id)).not.toBeNull()
  })

  it('an unknown section is the common not-found page', () => {
    renderWithSession(
      <Routes>
        <Route path="/admin/*" element={<Admin />} />
      </Routes>,
      { path: '/admin/alert-routing' },
    )
    expect(screen.getByRole('heading', { level: 1, name: 'Page not found' })).toBeInTheDocument()
  })
})
