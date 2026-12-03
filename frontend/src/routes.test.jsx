import { Suspense } from 'react'
import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import AppRoutes from './routes.jsx'
import { fakeFetch } from './test-utils.jsx'

const COLLECTOR = { state: 'running', last_round_at: new Date().toISOString(), period_seconds: 60, instances: { answering: 8, total: 12 } }

function visit(path, role) {
  vi.stubGlobal(
    'fetch',
    fakeFetch({
      '/auth/session': [200, { data: { state: 'active', operator: { username: role, display_name: 'Dana Martin', role }, scope: { whole_fleet: true, labels: [] }, csrf_token: 'x' } }],
      '/collector': [200, { data: COLLECTOR }],
    }),
  )
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Suspense fallback={null}>
        <AppRoutes />
      </Suspense>
    </MemoryRouter>,
  )
}

afterEach(() => vi.unstubAllGlobals())

describe('shell against the session contract', () => {
  it('shows the display name and opens without scope or collector', async () => {
    const fetch = fakeFetch({
      '/auth/session': [200, { data: { state: 'active', csrf_token: 'x', idle_minutes: 30, username: 'dana', operator: { id: 4, username: 'dana', display_name: 'Dana Martin', role: 'fleet_viewer' } } }],
    })
    vi.stubGlobal('fetch', fetch)
    render(
      <MemoryRouter initialEntries={['/overview']}>
        <Suspense fallback={null}>
          <AppRoutes />
        </Suspense>
      </MemoryRouter>,
    )
    expect(await screen.findByRole('heading', { level: 1, name: 'Fleet posture' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Account: Dana Martin, Fleet viewer' })).toHaveTextContent('DM')
    expect(screen.queryByRole('button', { name: /Scope/ })).toBeNull()
    await waitFor(() => expect(fetch.calls.some((c) => c.url.includes('/collector'))).toBe(true))
    expect(screen.queryByText(/instances answer/)).toBeNull()
    expect(fetch.calls.every((c) => !c.url.includes('scope='))).toBe(true)
  })
})

describe('routes', () => {
  it('opens the overview inside the shell and names the tab', async () => {
    visit('/', 'fleet_viewer')
    expect(await screen.findByRole('heading', { level: 1, name: 'Fleet posture' })).toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: 'Main navigation' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Skip to content' })).toHaveAttribute('href', '#view')
    expect(document.title).toBe('Fleet posture · UCM Console')
    expect(await screen.findByText('8 of 12 instances answer · read 0 s ago')).toBeInTheDocument()
  })

  it('gives the common not-found page to a page of another role', async () => {
    for (const path of ['/admin', '/audit', '/instances/add']) {
      const { unmount } = visit(path, 'fleet_operator')
      expect(await screen.findByRole('heading', { level: 1, name: 'Page not found' })).toBeInTheDocument()
      unmount()
    }
    visit('/admin', 'console_admin')
    expect(await screen.findByRole('heading', { level: 1, name: 'Administration' })).toBeInTheDocument()
  })

  it('gives the same page to an unknown route', async () => {
    visit('/trust', 'console_admin')
    expect(await screen.findByRole('heading', { level: 1, name: 'Page not found' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to the overview' })).toHaveAttribute('href', '/overview')
  })
})
