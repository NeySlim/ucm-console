import { screen, within } from '@testing-library/react'
import Rail from './Rail.jsx'
import TopBar from './TopBar.jsx'
import { renderWithSession, sessionOf } from '../test-utils.jsx'
import i18n from '../i18n/index.js'

const COLLECTOR = { state: 'running', last_round_at: new Date(Date.now() - 12000).toISOString(), period_seconds: 60, instances: { answering: 8, total: 12 } }

function railStructure() {
  const nav = screen.getByRole('navigation', { name: 'Main navigation' })
  const out = []
  for (const node of nav.children) {
    if (node.tagName === 'H3') out.push([node.getAttribute('aria-hidden') === 'true' ? '' : node.textContent, []])
    else out[out.length - 1][1].push(node.textContent)
  }
  return out
}

describe('Rail', () => {
  it('renders the MVP entries in their groups', () => {
    renderWithSession(<Rail role="console_admin" collector={COLLECTOR} version="0.1.0" />)
    expect(railStructure()).toEqual([
      ['Fleet', ['Overview', 'Instances']],
      ['Posture', ['Expiry', 'Backups', 'Versions and drift']],
      ['Operations', ['Alerts']],
      ['Evidence', ['Reports', 'Audit log']],
      ['', ['Administration']],
    ])
    expect(screen.getByRole('link', { name: 'UCM Console' })).toHaveAttribute('href', '/overview')
  })

  it('hides audit and administration from an operator', () => {
    for (const role of ['fleet_operator', 'fleet_viewer']) {
      const { container, unmount } = renderWithSession(<Rail role={role} collector={COLLECTOR} version="0.1.0" />, { session: sessionOf(role) })
      expect(screen.queryByRole('link', { name: 'Audit log' })).toBeNull()
      expect(screen.queryByRole('link', { name: 'Administration' })).toBeNull()
      expect(container.querySelector('a[href="/audit"], a[href="/admin"]')).toBeNull()
      expect(container.textContent).not.toMatch(/Audit log|Administration/)
      expect(railStructure()).toEqual([
        ['Fleet', ['Overview', 'Instances']],
        ['Posture', ['Expiry', 'Backups', 'Versions and drift']],
        ['Operations', ['Alerts']],
        ['Evidence', ['Reports']],
      ])
      unmount()
    }
  })

  it('does not render trust map, compliance, campaigns or search', () => {
    const session = sessionOf('console_admin')
    const { container } = renderWithSession(
      <>
        <Rail role="console_admin" collector={COLLECTOR} version="0.1.0" />
        <TopBar operator={session.operator} collector={COLLECTOR} menuOpen={false} onToggleMenu={() => {}} />
      </>,
      { session },
    )
    expect(container.textContent).not.toMatch(/Trust map|Compliance|Campaigns|Search|Find a certificate/)
    expect(screen.queryByRole('search')).toBeNull()
    expect(screen.queryByRole('searchbox')).toBeNull()
    expect(container.querySelector('a[href="/trust"], a[href="/compliance"], a[href="/campaigns"], a[href="/search"]')).toBeNull()
  })

  it('the freshness agrees with the number of instances that answer', async () => {
    const session = sessionOf('console_admin')
    const one = { ...COLLECTOR, instances: { answering: 1, total: 2 } }
    await i18n.changeLanguage('fr')
    try {
      const { unmount } = renderWithSession(<TopBar operator={session.operator} collector={one} menuOpen={false} onToggleMenu={() => {}} />, { session })
      expect(screen.getByText(/^1 instance sur 2 répond · lu /)).toBeInTheDocument()
      unmount()
      renderWithSession(<TopBar operator={session.operator} collector={COLLECTOR} menuOpen={false} onToggleMenu={() => {}} />, { session })
      expect(screen.getByText(/^8 instances sur 12 répondent · lu /)).toBeInTheDocument()
    } finally {
      await i18n.changeLanguage('en')
    }
  })

  it('marks the current entry', () => {
    const { unmount } = renderWithSession(<Rail role="console_admin" collector={COLLECTOR} version="0.1.0" />, { path: '/backups' })
    const nav = screen.getByRole('navigation', { name: 'Main navigation' })
    const current = within(nav).getAllByRole('link').filter((a) => a.getAttribute('aria-current') === 'page')
    expect(current.map((a) => a.textContent)).toEqual(['Backups'])
    expect(current[0]).toHaveClass('on')
    unmount()
    renderWithSession(<Rail role="console_admin" collector={COLLECTOR} version="0.1.0" />, { path: '/instances/42' })
    expect(screen.getByRole('link', { name: 'Instances' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: 'Overview' })).not.toHaveAttribute('aria-current')
  })
})

