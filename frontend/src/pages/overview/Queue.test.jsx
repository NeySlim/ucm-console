import { screen, within } from '@testing-library/react'
import { renderWithSession, sessionOf } from '../../test-utils.jsx'
import Queue, { aimedAt } from './Queue.jsx'
import { NOW, OVERVIEW } from './testing.js'

const line = (nature, extra = {}) => ({
  instance_id: 9, name: 'Lab cluster', dimension: 'availability', nature, verdict: 'action', params: {}, since: '2026-12-03T18:19:00+00:00', ...extra,
})
const viewer = { session: sessionOf('fleet_viewer') }

describe('Queue', () => {
  it('one row per cause in server order', () => {
    renderWithSession(<Queue lines={OVERVIEW.queue} now={NOW} />, viewer)
    const rows = [...document.querySelectorAll('.queue li[data-cause]')]
    // the eight instances whose key works from any address make one line, where the first of them stood
    expect(rows.map((r) => r.dataset.cause)).toEqual([
      '6:backup:backup_failed', '12:version:version_unsupported', '11:link:link_auth_failed', '5:link:link_tls_mismatch',
      '10:availability:down', '4:backup:backup_too_old', '4,6,7,2,1,3,8,9:link:key_no_network', '7:link:key_expires_soon',
      '8:availability:maintenance', '8:link:tls_expires_soon', '9:availability:nodes_not_answering',
    ])
    expect(screen.getByRole('region', { name: 'To handle' }).querySelector('header .num')).toHaveTextContent('11')
    expect(within(rows[6]).getByText('8 instances')).toBeInTheDocument()
    // first lines: glyph, title, detail, instance, age, action
    expect(within(rows[0]).getByText('The last scheduled backup failed')).toBeInTheDocument()
    expect(within(rows[0]).getByRole('img', { name: 'Action required' })).toBeInTheDocument()
    expect(within(rows[0]).getByRole('link', { name: 'Client A, recovery site' })).toHaveAttribute('href', '/instances/6')
    expect(within(rows[0]).getByText('for 1 min')).toBeInTheDocument()
    expect(within(rows[3]).getByText('TLS certificate changed')).toBeInTheDocument()
    expect(within(rows[3]).getByText(/The key pinned at enrolment no longer matches/)).toBeInTheDocument()
    expect(within(rows[5]).getByText('No backup archive for 46 hours')).toBeInTheDocument()
    expect(within(rows[5]).getByText('Objective: 24 h.')).toBeInTheDocument()
    expect(within(rows[5]).getByRole('img', { name: 'Needs attention' })).toBeInTheDocument()
    expect(screen.getByText('Sorted by urgency, then by age. One line per cause, not per instance.')).toBeInTheDocument()
  })

  it.each([
    ['link_tls_mismatch', { dimension: 'link' }, 'TLS certificate changed', 'Review', '/instances/9'],
    ['backup_failed', { dimension: 'backup' }, 'The last scheduled backup failed', 'Backups', '/backups'],
    ['backup_too_old', { dimension: 'backup', verdict: 'watch', params: { age_hours: 216, objective_hours: 24 } }, 'No backup archive for 9 days', 'Backups', '/backups'],
    ['down', { params: { since: '2026-12-03T18:19:00+00:00' } }, 'Unreachable for 26 minutes', 'Diagnose', '/instances/9'],
    ['key_expires_soon', { dimension: 'link', verdict: 'watch', params: { days: 9 } }, 'Console key expires in 9 days', 'Renew', '/instances/9#console-link'],
    ['nodes_not_answering', { verdict: 'watch', params: { answering_nodes: 2, nodes: 3 } }, '1 of 3 nodes stopped answering', 'Nodes', '/instances/9#nodes'],
    ['ca_expiring_critical', { dimension: 'expiry', params: { days: 21, cas_expiring: 1 } }, 'A CA expires in 21 days', 'Expiry', '/expiry'],
    ['link_auth_failed', { dimension: 'link' }, 'The instance refuses the console key', 'Diagnose', '/instances/9'],
    ['link_identity_changed', { dimension: 'link' }, 'Identity changed', 'Review', '/instances/9'],
    ['safe_mode', { params: { since: '2026-12-03T16:45:00+00:00' } }, 'In safe mode for 2 hours', 'Diagnose', '/instances/9'],
    ['version_behind', { dimension: 'version', params: { behind: 2, version: '3.3', current: '3.5' } }, 'Two releases behind', 'Versions', '/versions'],
    ['version_behind', { dimension: 'version', params: { behind: 4, version: '3.1', current: '3.5' } }, '4 releases behind', 'Versions', '/versions'],
    ['version_older_major', { dimension: 'version', params: { version: '2.9', current: '3.5' } }, 'Runs 2.9, an older major release', 'Versions', '/versions'],
    ['no_valid_ca', { dimension: 'expiry', verdict: 'watch', params: { cas_total: 2 } }, 'No active CA: each one has expired or been revoked', 'Expiry', '/expiry'],
    ['backup_no_archive_yet', { dimension: 'backup', verdict: 'watch', params: { objective_hours: 168 } }, 'Scheduled, no archive yet, objective 168 h', 'Backups', '/backups'],
  ])('each cause links to its place: %s', (nature, extra, title, action, href) => {
    renderWithSession(<Queue lines={[line(nature, extra)]} now={NOW} />, viewer)
    const row = document.querySelector('.queue li[data-cause]')
    expect(within(row).getByText(title)).toBeInTheDocument()
    expect(within(row).getByRole('link', { name: action })).toHaveAttribute('href', href)
  })

  it.each([
    ['ca_expiring_critical', { dimension: 'expiry', params: { days: 21, cas_expiring: 1 } }, /Renew it on its instance before then/],
    ['down', { params: { since: '2026-12-03T18:19:00+00:00' } }, /The figures shown for it are those of its last answer/],
    ['maintenance', { verdict: 'watch' }, /It still answers: its figures are current/],
    ['tls_expires_soon', { dimension: 'link', verdict: 'watch', params: { days: 33 } }, /Renew it on the instance before then/],
  ])('a cause says what to do in a second phrase: %s', (nature, extra, detail) => {
    renderWithSession(<Queue lines={[line(nature, extra)]} now={NOW} />, viewer)
    expect(document.querySelector('.queue li[data-cause] .d')).toHaveTextContent(detail)
  })

  it('opens the certificate review in place for an administrator', () => {
    renderWithSession(<Queue lines={[line('link_tls_mismatch', { dimension: 'link' })]} now={NOW} />)
    const row = document.querySelector('.queue li[data-cause]')
    expect(within(row).getByRole('button', { name: 'Review' })).toBeInTheDocument()
    expect(within(row).queryByRole('link', { name: 'Review' })).toBeNull()
  })

  it('one line per cause: the instances of a same cause are counted and listed on it', () => {
    const lines = [
      line('backup_failed', { dimension: 'backup', instance_id: 3, name: 'Branch office', since: '2026-12-03T10:00:00+00:00' }),
      line('down', { instance_id: 4, name: 'Edge container' }),
      line('backup_failed', { dimension: 'backup', instance_id: 6, name: 'Client A, recovery site', since: '2026-12-02T10:00:00+00:00' }),
      line('backup_failed', { dimension: 'backup', instance_id: 9, name: 'Lab cluster' }),
    ]
    renderWithSession(<Queue lines={lines} now={NOW} />, viewer)
    const rows = [...document.querySelectorAll('.queue li[data-cause]')]
    expect(rows).toHaveLength(2)
    expect(screen.getByRole('region', { name: 'To handle' }).querySelector('header .num')).toHaveTextContent('2')
    expect(within(rows[0]).getByText('The last scheduled backup failed')).toBeInTheDocument()
    expect(within(rows[0]).getByText('3 instances')).toBeInTheDocument()
    expect(within(rows[0]).getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual(['/instances/3', '/instances/6', '/instances/9', '/backups'])
    // the age of a cause is that of its oldest instance
    expect(within(rows[0]).getByText('for 32 h')).toBeInTheDocument()
    expect(within(rows[1]).getByText(/^Unreachable/)).toBeInTheDocument()
    expect(within(rows[1]).queryByText(/instances$/)).toBeNull()
  })

  it('instances down or in safe mode for different times make one line, aged by the oldest', () => {
    const lines = [
      line('down', { instance_id: 4, name: 'Edge container', params: { since: '2026-12-03T18:00:00+00:00' } }),
      line('down', { instance_id: 7, name: 'Client B', params: { since: '2026-12-03T15:00:00+00:00' } }),
      line('safe_mode', { instance_id: 3, name: 'Branch office', params: { since: '2026-12-03T17:00:00+00:00' } }),
      line('safe_mode', { instance_id: 6, name: 'Client A, recovery site', params: { since: '2026-12-03T18:00:00+00:00' } }),
    ]
    renderWithSession(<Queue lines={lines} now={NOW} />, viewer)
    const rows = [...document.querySelectorAll('.queue li[data-cause]')]
    expect(rows).toHaveLength(2)
    expect(within(rows[0]).getByText('2 instances')).toBeInTheDocument()
    expect(within(rows[0]).getByText(/^Unreachable for 3 h/)).toBeInTheDocument()
    expect(within(rows[1]).getByText('2 instances')).toBeInTheDocument()
    expect(within(rows[1]).getByText(/^In safe mode for 1 h/)).toBeInTheDocument()
  })

  it('instances down where the oldest is not the first: no action aimed at one instance, a chip for each', () => {
    const lines = [
      line('down', { instance_id: 4, name: 'Edge container', params: { since: '2026-12-03T18:00:00+00:00' } }),
      line('down', { instance_id: 7, name: 'Client B', params: { since: '2026-12-03T15:00:00+00:00' } }),
    ]
    renderWithSession(<Queue lines={lines} now={NOW} />, viewer)
    const rows = [...document.querySelectorAll('.queue li[data-cause]')]
    expect(rows).toHaveLength(1)
    expect(within(rows[0]).getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual(['/instances/4', '/instances/7'])
    expect(within(rows[0]).queryByRole('link', { name: 'Diagnose' })).toBeNull()
  })

  it('an action is aimed at an instance by its exact path, never a prefix', () => {
    expect(aimedAt('/instances/1', 1)).toBe(true)
    expect(aimedAt('/instances/1#nodes', 1)).toBe(true)
    expect(aimedAt('/instances/12', 1)).toBe(false)
    expect(aimedAt('/instances/12#nodes', 1)).toBe(false)
    expect(aimedAt('/backups', 1)).toBe(false)
  })

  it('a cause on several instances points to each instance, not to one of them', () => {
    const lines = [line('link_auth_failed', { dimension: 'link', instance_id: 3, name: 'Branch office' }), line('link_auth_failed', { dimension: 'link' })]
    renderWithSession(<Queue lines={lines} now={NOW} />, viewer)
    const rows = [...document.querySelectorAll('.queue li[data-cause]')]
    expect(rows).toHaveLength(1)
    expect(within(rows[0]).getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual(['/instances/3', '/instances/9'])
  })

  it('empty state', () => {
    renderWithSession(<Queue lines={[]} now={NOW} />, viewer)
    const only = document.querySelectorAll('.queue li')
    expect(only).toHaveLength(1)
    expect(within(only[0]).getByText('Nothing to handle in this scope')).toBeInTheDocument()
    expect(within(only[0]).getByRole('img', { name: 'In order' })).toBeInTheDocument()
  })

  it('an empty queue over an unread scope is not read', () => {
    renderWithSession(<Queue lines={[]} unread now={NOW} />, viewer)
    const only = document.querySelectorAll('.queue li')
    expect(only).toHaveLength(1)
    expect(within(only[0]).getByText('Not read', { selector: '.w' })).toBeInTheDocument()
    expect(within(only[0]).getByRole('img', { name: 'Not read' })).toBeInTheDocument()
    expect(within(only[0]).queryByText('Nothing to handle in this scope')).toBeNull()
  })
})
