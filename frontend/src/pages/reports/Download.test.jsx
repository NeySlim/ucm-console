import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Route, Routes } from 'react-router'
import Reports from './index.jsx'
import { catalogueFor, reportsFetch } from './testing.js'
import { setScope } from '../../scope/store.js'
import { renderWithSession, sessionOf } from '../../test-utils.jsx'

const PDF = new TextEncoder().encode('%PDF-1.7 report of client:a')

let saved
const browserUrl = { create: URL.createObjectURL, revoke: URL.revokeObjectURL }
beforeEach(() => {
  saved = []
  // the browser's side of a download: the object handed to the link, the name it carries, the click
  URL.createObjectURL = vi.fn((blob) => {
    saved.push({ blob })
    return 'blob:console.test/1'
  })
  URL.revokeObjectURL = vi.fn()
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function click() {
    saved.at(-1).href = this.getAttribute('href')
    saved.at(-1).name = this.download
  })
})
afterEach(() => {
  URL.createObjectURL = browserUrl.create
  URL.revokeObjectURL = browserUrl.revoke
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

function open(generate) {
  const session = sessionOf('fleet_operator', { labels: [{ name: 'client:a', instances: 2 }] })
  const api = reportsFetch({ catalogue: catalogueFor('fleet_operator'), generate })
  vi.stubGlobal('fetch', api.fetch)
  renderWithSession(
    <Routes>
      <Route path="/reports" element={<Reports />} />
    </Routes>,
    { session, path: '/reports' },
  )
  return api
}

const card = (name) => screen.findByRole('group', { name })

describe('Download', () => {
  it('posts with the CSRF token and saves the file', async () => {
    const api = open(() => [200, PDF, { 'Content-Type': 'application/pdf', 'Content-Disposition': 'attachment; filename="fleet_posture-2026-11.pdf"', 'Cache-Control': 'no-store' }])
    await screen.findByRole('heading', { level: 4, name: 'Fleet posture report' })
    fireEvent.click(within(await card('Fleet posture')).getByRole('button', { name: 'Download PDF' }))
    await waitFor(() => expect(saved[0]?.name).toBe('fleet_posture-2026-11.pdf'))
    const [post] = api.calls.filter((c) => c.method === 'POST')
    expect(post.path).toBe('/reports/fleet_posture')
    expect(post.headers['X-CSRF-Token']).toBe('csrf-test-token')
    // the choices travel in the body of the write, the address names none of them
    expect(post.body).toEqual({ format: 'pdf', period: '2026-11', lang: 'en', scope: 'client:a' })
    expect(post.query).toEqual({})
    // the same scope, period and language as the preview shown
    const [preview] = api.previews()
    expect(preview.query).toEqual({ period: post.body.period, lang: post.body.lang, scope: post.body.scope })
    // the file the server returned, handed to the browser from memory
    expect(saved[0].href).toBe('blob:console.test/1')
    expect([...new Uint8Array(await saved[0].blob.arrayBuffer())]).toEqual([...PDF])
    expect(document.querySelector('a[download]')).toBeNull()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('posts with the CSRF token and saves the file: CSV of another card, name kept plain', async () => {
    const api = open(() => [200, new TextEncoder().encode('Release currency\n'), { 'Content-Type': 'text/csv; charset=utf-8', 'Content-Disposition': 'attachment; filename="../x/evil name.csv"' }])
    fireEvent.click(within(await card('Release currency')).getByRole('button', { name: 'Download CSV' }))
    await waitFor(() => expect(saved).toHaveLength(1))
    expect(api.calls.find((c) => c.method === 'POST').body.format).toBe('csv')
    // a name the interface does not trust falls back to its own
    expect(saved[0].name).toBe('release_currency-2026-11.csv')
  })

  it('shows a refusal', async () => {
    open(() => [404, { error: { code: 'unknown_scope', message: 'No such label in your scope.' } }])
    const pdf = within(await card('Backup evidence')).getByRole('button', { name: 'Download PDF' })
    fireEvent.click(pdf)
    const alert = await within(await card('Backup evidence')).findByRole('alert')
    expect(alert).toHaveTextContent('This label is not in your scope: the console refused the report.')
    expect(saved).toEqual([])
    expect(pdf).toBeEnabled()
  })

  it('shows a refusal: of the role, and in the preview', async () => {
    const session = sessionOf('fleet_operator', { labels: [{ name: 'client:a', instances: 2 }] })
    const api = reportsFetch({
      catalogue: catalogueFor('fleet_operator'),
      preview: () => [404, { error: { code: 'unknown_scope', message: 'No such label in your scope.' } }],
      generate: () => [403, { error: { code: 'forbidden', message: 'This report is for console administrators.' } }],
    })
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Routes><Route path="/reports" element={<Reports />} /></Routes>, { session, path: '/reports' })
    const preview = await waitFor(() => {
      const found = document.querySelector('[data-card="preview"]')
      expect(found).not.toBeNull()
      return found
    })
    expect(await within(preview).findByRole('alert')).toHaveTextContent('This label is not in your scope: the console refused the report.')
    // a role refused on an open report (policy) is not said to be the administrators'
    fireEvent.click(within(await card('Fleet posture')).getByRole('button', { name: 'Download CSV' }))
    expect(await within(await card('Fleet posture')).findByRole('alert')).toHaveTextContent('The console refused this report.')
  })

  it('shows a refusal: console activity is for administrators', async () => {
    const session = sessionOf('console_admin')
    const api = reportsFetch({
      catalogue: catalogueFor('console_admin'),
      generate: () => [403, { error: { code: 'forbidden', message: 'This report is for console administrators.' } }],
    })
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Routes><Route path="/reports" element={<Reports />} /></Routes>, { session, path: '/reports' })
    fireEvent.click(within(await card('Console activity')).getByRole('button', { name: 'Download PDF' }))
    expect(await within(await card('Console activity')).findByRole('alert')).toHaveTextContent('This report is for console administrators: the console refused it.')
  })

  it.each([
    [400, { error: { code: 'invalid_period', message: 'period is YYYY-MM.' } }, 'The console refused this report.'],
    [429, { error: { code: 'rate_limited', message: 'Slow down.' } }, 'The console refused this report.'],
    [500, { error: { code: 'internal', message: 'x' } }, 'The console did not answer.'],
  ])('shows a refusal: any other answer %i', async (status, body, words) => {
    open(() => [status, body])
    fireEvent.click(within(await card('Backup evidence')).getByRole('button', { name: 'Download PDF' }))
    expect(await within(await card('Backup evidence')).findByRole('alert')).toHaveTextContent(words)
  })

  it('shows a refusal: gone once the rail names another scope', async () => {
    const session = sessionOf('fleet_operator')
    const api = reportsFetch({ catalogue: catalogueFor('fleet_operator'), generate: () => [404, { error: { code: 'unknown_scope', message: 'No such label in your scope.' } }] })
    vi.stubGlobal('fetch', api.fetch)
    renderWithSession(<Routes><Route path="/reports" element={<Reports />} /></Routes>, { session, path: '/reports' })
    fireEvent.click(within(await card('Backup evidence')).getByRole('button', { name: 'Download PDF' }))
    await within(await card('Backup evidence')).findByRole('alert')
    act(() => {
      expect(setScope('env:production')).toBe(true)
    })
    await waitFor(() => expect(within(screen.getByRole('group', { name: 'Backup evidence' })).queryByRole('alert')).toBeNull())
  })

  it('shows a refusal: no answer at all', async () => {
    const api = open()
    const answered = api.fetch
    vi.stubGlobal('fetch', (url, init = {}) => (init.method === 'POST' ? Promise.reject(new TypeError('Failed to fetch')) : answered(url, init)))
    fireEvent.click(within(await card('Backup evidence')).getByRole('button', { name: 'Download PDF' }))
    expect(await within(await card('Backup evidence')).findByRole('alert')).toHaveTextContent('The console did not answer.')
  })
})
