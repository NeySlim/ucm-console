import { hoursAgoText } from '../../components/Ago.jsx'
import { dataOf, durationText, secondsSince, verdictOf } from './data.js'

// The six dimensions of the MVP, in the mockup's order; revocation waits for its data (choice 6)
export const DIMENSIONS = ['availability', 'expiry', 'backup', 'version', 'compliance', 'link']
export const DIMENSION_NAME = {
  availability: 'posture:dimension.availability',
  expiry: 'posture:dimension.expiry',
  backup: 'posture:dimension.backup',
  version: 'posture:dimension.version',
  compliance: 'posture:dimension.compliance',
  link: 'posture:dimension.link',
}

const NOT_READ = 'common:verdict.na'

// The availability of an instance the console could not read: what its state says
const UNREAD_STATE = {
  auth_failed: 'posture:code.refusesKey',
  tls_mismatch: 'posture:code.pinMismatch',
  identity_changed: 'common:state.identity_changed',
  pending: 'common:state.pending',
}
const STATE_NAME = { degraded: 'common:state.degraded', maintenance: 'common:state.maintenance', safe_mode: 'common:state.safe_mode' }

const SIMPLE = {
  link_auth_failed: 'posture:code.link_auth_failed',
  link_tls_mismatch: 'posture:code.link_tls_mismatch',
  link_identity_changed: 'posture:code.link_identity_changed',
  key_no_expiry: 'posture:code.key_no_expiry',
  key_no_network: 'posture:code.key_no_network',
  legacy_instance: 'posture:code.legacy_instance',
  no_ca: 'posture:code.no_ca',
  no_valid_ca: 'posture:code.no_valid_ca',
  backup_not_scheduled: 'posture:code.backup_not_scheduled',
  version_current: 'posture:code.version_current',
  version_ahead: 'posture:code.version_current',
  version_unsupported: 'posture:code.version_unsupported',
  fips_active: 'posture:code.fips_active',
  fips_inactive: 'posture:code.fips_inactive',
  fips_not_requested: 'posture:code.fips_not_requested',
  nodes_not_read: 'posture:code.nodes_not_read',
}

/**
 * The sentence of one dimension's finding (`code`, `params` of B8). `context`: the instance, its state view and
 * `now`, for what the finding does not carry (trust mode, age of the newest archive).
 */
export function sentence(t, finding, { instance, state, now = Date.now() } = {}) {
  const code = finding?.code
  const p = finding?.params && typeof finding.params === 'object' ? finding.params : {}
  if (SIMPLE[code]) return t(SIMPLE[code])
  switch (code) {
    case 'up':
      return p.nodes ? t('posture:code.upNodes', { count: p.nodes }) : t('posture:code.up')
    case 'degraded':
    case 'maintenance':
    case 'safe_mode':
      return t(STATE_NAME[code])
    case 'down': {
      const d = durationText(t, secondsSince(p.since, now))
      return d ? t('posture:code.down', { duration: d }) : t('common:state.down')
    }
    case 'nodes_not_answering':
      return t('posture:code.nodesNotAnswering', { count: Math.max(0, (p.nodes ?? 0) - (p.answering_nodes ?? 0)), nodes: p.nodes ?? 0 })
    case 'availability_not_read':
      if (p.state === 'unsupported') return instance?.version ? t('posture:code.noStateRoute', { version: instance.version }) : t('common:state.unsupported')
      return UNREAD_STATE[p.state] ? t(UNREAD_STATE[p.state]) : t(NOT_READ)
    case 'availability_stale': {
      const d = durationText(t, p.age_seconds)
      return d ? t('posture:code.availability_stale', { duration: d }) : t(NOT_READ)
    }
    case 'link_ok': {
      const end = instance?.key_expires_at ? new Date(instance.key_expires_at).getTime() : NaN
      if (Number.isNaN(end)) return t('common:verdict.ok')
      const days = Math.max(0, Math.floor((end - now) / 86400000))
      return instance?.trust_mode === 'pin' ? t('posture:code.link_ok', { days }) : t('posture:code.link_okTrusted', { days })
    }
    case 'key_expires_soon':
      return t('posture:code.key_expires_soon', { days: p.days ?? 0 })
    case 'tls_expires_soon':
      return t('posture:code.tls_expires_soon', { days: p.days ?? 0 })
    case 'ca_ok':
      return p.days == null ? t('common:verdict.ok') : t('posture:code.ca_ok', { days: p.days })
    case 'ca_expiring_warning':
    case 'ca_expiring_critical':
      if (p.days == null) return t(code === 'ca_expiring_critical' ? 'common:verdict.bad' : 'common:verdict.warn')
      return t('posture:code.ca_expires_in', { days: p.days })
    case 'backup_ok':
      return t('posture:code.backup_ok', { ago: hoursAgoText(t, p.age_hours) })
    case 'backup_too_old':
      return t('posture:code.backup_too_old', { ago: hoursAgoText(t, p.age_hours), hours: p.objective_hours })
    case 'backup_failed': {
      const archive = dataOf(state)?.backup?.last_archive_at
      const age = secondsSince(archive, now)
      return age == null ? t('posture:code.backup_failed') : t('posture:code.backup_failedArchive', { ago: hoursAgoText(t, age / 3600) })
    }
    case 'backup_no_archive_yet':
      return t('posture:code.backup_no_archive_yet')
    case 'version_behind':
      if ((p.behind ?? 0) >= 3) return t('posture:code.version_behind_many', { count: p.behind })
      return p.behind === 2 ? t('posture:code.version_behind_two') : t('posture:code.version_available', { current: p.current })
    case 'version_older_pre_release':
      return t('posture:code.version_available', { current: p.current })
    case 'version_older_major':
      return t('posture:code.version_older_major', { current: p.current })
    default:
      return t(NOT_READ)
  }
}

/** How a finding is drawn: the server's verdict, except FIPS not requested, neutral (choice 6). */
export const toneOf = (finding) => (finding?.code === 'fips_not_requested' ? 'na' : verdictOf(finding?.verdict))
