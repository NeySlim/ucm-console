import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Route, Routes } from 'react-router'
import Reports from './index.jsx'
import { catalogueFor, reportsFetch } from './testing.js'
import { renderWithSession, sessionOf } from '../../test-utils.jsx'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

const CLIENT_A = { labels: [{ name: 'client:a', instances: 2 }] }

function open({ role = 'console_admin', path = '/reports', session, catalogue } = {}) {
  const s = session ?? sessionOf(role, role === 'console_admin' ? {} : CLIENT_A)
  const api = reportsFetch({ catalogue: catalogue ?? catalogueFor(s.operator.role) })
  vi.stubGlobal('fetch', api.fetch)
  renderWithSession(
    <Routes>
      <Route path="/reports" element={<Reports />} />
    </Routes>,
    { session: s, path },
  )
  return api
}

const cardTitles = async () => {
  await screen.findByRole('heading', { level: 1, name: 'Reports' })
  const list = await waitFor(() => {
    const found = document.querySelector('[data-card="reports"]')
    expect(found).not.toBeNull()
    return found
  })
  return within(list).getAllByRole('group').map((g) => g.getAttribute('data-report'))
}

describe('Reports', () => {
  it('catalogue follows the role', async () => {
    open({ role: 'fleet_operator' })
    expect(await cardTitles()).toEqual(['fleet_posture', 'expiry_forecast', 'backup_evidence', 'release_currency'])
    expect(screen.queryByText('Console activity')).toBeNull()
    // each card: its sentence, a PDF and a CSV button
    const card = screen.getByRole('group', { name: 'Expiry forecast' })
    expect(within(card).getByText('What expires in the next 12 months and who renews it.')).toBeInTheDocument()
    expect(within(card).getByRole('button', { name: 'Download PDF' })).toHaveTextContent('PDF')
    expect(within(card).getByRole('button', { name: 'Download CSV' })).toHaveTextContent('CSV')
  })

  it('catalogue follows the role: console activity for an administrator', async () => {
    open({ role: 'console_admin' })
    expect(await cardTitles()).toEqual(['fleet_posture', 'expiry_forecast', 'backup_evidence', 'release_currency', 'console_activity'])
    expect(screen.getByRole('group', { name: 'Console activity' })).toHaveTextContent('Who did what from the console, with the chain of the audit log verified.')
  })

  it('no cryptographic inventory, no schedule card', async () => {
    // a nature the interface does not know is not drawn, even when a server lists it
    open({ catalogue: catalogueFor('console_admin', { extra: ['cryptographic_inventory'] }) })
    expect(await cardTitles()).not.toContain('cryptographic_inventory')
    for (const text of [/Cryptographic inventory/, /Sent on a schedule/, /every Monday/, /1st of each month/, /Algorithms and key sizes/]) {
      expect(screen.queryByText(text)).toBeNull()
    }
    expect(screen.queryByRole('table', { name: /schedule/i })).toBeNull()
  })

  it('preselects the report from the query', async () => {
    const api = open({ path: '/reports?kind=expiry_forecast' })
    await cardTitles()
    expect(within(screen.getByRole('group', { name: 'Expiry forecast' })).getByRole('button', { name: 'Expiry forecast' })).toHaveAttribute('aria-pressed', 'true')
    expect(within(screen.getByRole('group', { name: 'Fleet posture' })).getByRole('button', { name: 'Fleet posture' })).toHaveAttribute('aria-pressed', 'false')
    expect(await screen.findByRole('heading', { level: 4, name: 'Expiry forecast report' })).toBeInTheDocument()
    expect(api.previews().map((c) => c.path)).toEqual(['/reports/expiry_forecast/preview'])
    // another card chosen: its preview
    fireEvent.click(within(screen.getByRole('group', { name: 'Backup evidence' })).getByRole('button', { name: 'Backup evidence' }))
    expect(await screen.findByRole('heading', { level: 4, name: 'Backup evidence report' })).toBeInTheDocument()
    expect(api.previews().at(-1).path).toBe('/reports/backup_evidence/preview')
  })

  it('preselects the report from the query: an unknown or refused kind falls back to the first', async () => {
    const api = open({ role: 'fleet_viewer', path: '/reports?kind=console_activity', session: sessionOf('fleet_viewer', CLIENT_A) })
    await cardTitles()
    expect(await screen.findByRole('heading', { level: 4, name: 'Fleet posture report' })).toBeInTheDocument()
    expect(api.previews().map((c) => c.path)).toEqual(['/reports/fleet_posture/preview'])
  })

  it('default period is the previous calendar month', async () => {
    const api = open({ role: 'fleet_operator' })
    const period = await screen.findByRole('combobox', { name: 'Period' })
    expect(period).toHaveValue('2026-11')
    expect(within(period).getByRole('option', { selected: true })).toHaveTextContent('November 2026')
    // the month under way and the 13 months the daily aggregates keep, newest first
    const options = within(period).getAllByRole('option').map((o) => o.value)
    expect(options[0]).toBe('2026-12')
    expect(options.at(-1)).toBe('2025-11')
    expect(options).toHaveLength(14)
    await waitFor(() => expect(api.previews()).toHaveLength(1))
    expect(api.previews()[0].query).toEqual({ period: '2026-11', lang: 'en', scope: 'client:a' })
    fireEvent.change(period, { target: { value: '2026-10' } })
    await waitFor(() => expect(api.previews().at(-1).query.period).toBe('2026-10'))
  })

  it('a period asked beyond the months kept falls back to the default', async () => {
    open({ role: 'fleet_operator', path: '/reports?nature=fleet_posture&period=2020-01' })
    expect(await screen.findByRole('combobox', { name: 'Period' })).toHaveValue('2026-11')
  })

  it('console activity reaches every month the server takes: the audit log is never purged', async () => {
    open({ path: '/reports?kind=console_activity&period=2020-01' })
    const period = await screen.findByRole('combobox', { name: 'Period' })
    expect(period).toHaveValue('2020-01')
    const options = within(period).getAllByRole('option').map((o) => o.value)
    expect(options[0]).toBe('2026-12')
    expect(options.at(-1)).toBe('2000-01')
  })

  it('default period is the previous calendar month: by the browser when the server gives none', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2027-01-15T10:00:00Z'))
    open({ catalogue: catalogueFor('console_admin', { defaultPeriod: null }) })
    expect(await screen.findByRole('combobox', { name: 'Period' })).toHaveValue('2026-12')
  })
})
