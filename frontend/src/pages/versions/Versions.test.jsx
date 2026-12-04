import { screen, within } from '@testing-library/react'
import Versions from './index.jsx'
import { fakeApi, ok } from '../admin/testing.js'
import { renderWithSession } from '../../test-utils.jsx'

afterEach(() => vi.unstubAllGlobals())

const ROWS = [
  { instance_id: 1, name: 'Production PKI', version: '3.4', channel: 'stable', verdict: 'watch', code: 'version_behind', params: { behind: 1, version: '3.4', current: '3.5' }, package: 'deb', database: { engine: 'postgresql', server_version: '16.4' } },
  { instance_id: 2, name: 'Issuing EU', version: '3.4', channel: 'stable', verdict: 'watch', code: 'version_behind', params: { behind: 1, version: '3.4', current: '3.5' }, package: 'rpm-el9', database: { engine: 'postgresql', server_version: '16.4' } },
  { instance_id: 5, name: 'Client A', version: '3.5', channel: 'stable', verdict: 'ok', code: 'version_current', params: { behind: 0 }, package: 'container', database: { engine: 'sqlite', server_version: '3.46' } },
  { instance_id: 10, name: 'Edge container', version: '3.3', channel: 'stable', verdict: 'action', code: 'version_behind', params: { behind: 2, version: '3.3', current: '3.5' }, package: 'container', database: null },
  { instance_id: 3, name: 'Root authority', version: '3.1', channel: 'stable', verdict: 'action', code: 'version_behind', params: { behind: 4, version: '3.1', current: '3.5' }, package: 'rpm-el8', database: null },
  { instance_id: 4, name: 'Branch office', version: '2.254', channel: 'stable', verdict: 'action', code: 'version_older_major', params: { version: '2.254', current: '3.5' }, package: 'deb', database: null },
  { instance_id: 9, name: 'Lab cluster', version: '3.6', channel: 'stable', verdict: 'ok', code: 'version_ahead', params: { behind: 0, version: '3.6', current: '3.5' }, package: 'deb', database: null },
  { instance_id: 12, name: 'Legacy', url: 'https://legacy.example.com', version: null, channel: null, verdict: 'action', code: 'version_unsupported', params: {}, package: null, database: null },
]
const DIST = [{ version: '3.3', instances: 1 }, { version: '3.4', instances: 2 }, { version: '3.5', instances: 1 }, { version: null, instances: 1 }]

function server(current) {
  return fakeApi((c) => (c.path === '/posture/versions' ? ok({ current, flagged: [], versions: ROWS, distribution: DIST }) : null))
}

const rowOf = async (name) => within((await screen.findByRole('link', { name })).closest('tr')).getAllByRole('cell').map((c) => c.textContent.trim())

describe('Versions', () => {
  it('current release and its source', async () => {
    vi.stubGlobal('fetch', server({ stable: { version: '3.5', source: 'announced', instance_id: 5, name: 'Client A' } }).fetch)
    renderWithSession(<Versions />, { path: '/versions' })
    const current = await screen.findByText('Current release: 3.5')
    expect(current).toHaveAttribute('title', 'Announced as available by Client A')
    // information only: nothing on the page starts from it
    expect(screen.queryByRole('button')).toBeNull()
    expect(screen.getByText('3.5', { selector: '.dist-legend b' }).parentElement).toHaveTextContent('3.51 instance · current')
    expect(screen.getByText('3.4', { selector: '.dist-legend b' }).parentElement).toHaveTextContent('3.42 instances')
    expect(screen.getByRole('img', { name: 'Instances by version' }).children).toHaveLength(4)
    expect(await rowOf('Production PKI')).toEqual(['Production PKI', '3.4', '3.5 available', 'DEB', 'PostgreSQL 16.4'])
    expect(await rowOf('Issuing EU')).toEqual(['Issuing EU', '3.4', '3.5 available', 'RPM (EL 9)', 'PostgreSQL 16.4'])
    expect(await rowOf('Client A')).toEqual(['Client A', '3.5', 'Up to date', 'Container', 'SQLite 3.46'])
    expect(await rowOf('Edge container')).toEqual(['Edge container', '3.3', 'Two releases behind', 'Container', '–'])
    expect(await rowOf('Legacy')).toEqual(['Legacylegacy.example.com', '–', 'Too old', '–', '–'])
    // the posture phrases for three releases behind or more, an older major release and a release ahead
    expect(await rowOf('Root authority')).toEqual(['Root authority', '3.1', '4 releases behind', 'RPM (EL 8)', '–'])
    expect(await rowOf('Branch office')).toEqual(['Branch office', '2.254', 'Older major release, 3.5 available', 'DEB', '–'])
    expect(await rowOf('Lab cluster')).toEqual(['Lab cluster', '3.6', 'Ahead of 3.5', 'DEB', '–'])
  })

  it('names each instance with its address, as Instances does', async () => {
    vi.stubGlobal('fetch', server({ stable: { version: '3.5', source: 'announced', instance_id: 5, name: 'Client A' } }).fetch)
    renderWithSession(<Versions />, { path: '/versions' })
    await screen.findByRole('link', { name: 'Legacy' })
    expect(screen.getByText('legacy.example.com')).toHaveClass('sub')
  })

  it('source is unnamed outside the scope', async () => {
    vi.stubGlobal('fetch', server({ stable: { version: '3.6', source: 'running', instance_id: null, name: null } }).fetch)
    renderWithSession(<Versions />, { path: '/versions' })
    expect(await screen.findByText('Current release: 3.6')).toHaveAttribute('title', 'Highest release running, on an instance outside your scope')
  })

  it('a hidden announced source and two channels', async () => {
    vi.stubGlobal('fetch', server({
      beta: { version: '3.6-rc1', source: 'announced', instance_id: null, name: null },
      stable: { version: '3.5', source: 'running', instance_id: 5, name: 'Client A' },
    }).fetch)
    renderWithSession(<Versions />, { path: '/versions' })
    expect(await screen.findByText('Current release: 3.6-rc1 (beta)')).toHaveAttribute('title', 'Announced as available by an instance outside your scope')
    expect(screen.getByText('Current release: 3.5 (stable)')).toHaveAttribute('title', 'Highest release running, on Client A')
  })

  it('no baseline card, no campaign button', async () => {
    vi.stubGlobal('fetch', server({ stable: { version: '3.5', source: 'announced', instance_id: 5, name: 'Client A' } }).fetch)
    renderWithSession(<Versions />, { path: '/versions' })
    await rowOf('Legacy')
    expect(screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual(['Releases in the fleet', 'Software by instance'])
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Instance', 'Version', 'Verdict', 'Package', 'Database'])
    expect(screen.queryByText(/Baseline|Campaign|How it updates|Deviating/)).toBeNull()
    expect(screen.queryByRole('button')).toBeNull()
  })
})
