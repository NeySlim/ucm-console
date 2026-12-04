import { agoText, hoursAgoText } from '../../components/Ago.jsx'
import { VERDICT_LABEL } from '../../components/Verdict.jsx'

// The posture of B8 (docs/API.md "Posture") as the interface draws it: the verdict of the server mapped to
// the glyphs, and one sentence per phrase code. Keys are named in full: scripts/check-i18n.mjs reads them.

/** Server verdict to the glyph of the mockup; anything else (unread or unknown) is "Not read". */
export const GLYPH = { ok: 'ok', watch: 'warn', action: 'bad', unread: 'na' }

export const DIMENSIONS = {
  availability: { label: 'posture:dimension.availability', icon: 'wave' },
  expiry: { label: 'posture:dimension.expiry', icon: 'clock' },
  backup: { label: 'posture:dimension.backup', icon: 'archive' },
  version: { label: 'posture:dimension.version', icon: 'layers' },
  compliance: { label: 'posture:dimension.compliance', icon: 'shield' },
  link: { label: 'posture:dimension.link', icon: 'key' },
}

/** The glyph of one judged dimension: "FIPS mode not requested" is neutral (nothing asked, nothing judged). */
export function glyphOf(judged) {
  if (!judged) return 'na'
  if (judged.code === 'fips_not_requested') return 'na'
  return GLYPH[judged.verdict] ?? 'na'
}

/** The worst glyph of a tally `{ok, watch, action, unread}`: what was not read is never "In order". */
export function worstOf(tally) {
  if (!tally) return 'na'
  if (tally.action > 0) return 'bad'
  if (tally.watch > 0) return 'warn'
  if (tally.unread > 0) return 'na'
  return 'ok'
}

const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const secondsSince = (iso, now) => {
  const at = iso ? Date.parse(iso) : NaN
  return Number.isNaN(at) ? null : Math.max(0, (now - at) / 1000)
}

/** The mockup's short age ("26 min", "2 h", "9 d"). */
export function shortAge(t, seconds) {
  if (seconds == null) return null
  const s = Math.max(0, seconds)
  if (s < 3600) return t('posture:age.minutes', { count: Math.max(1, Math.floor(s / 60)) })
  if (s < 48 * 3600) return t('posture:age.hours', { count: Math.floor(s / 3600) })
  return t('posture:age.days', { count: Math.floor(s / 86400) })
}

/** A spelled duration ("26 minutes", "46 hours", "9 days"). */
export function duration(t, seconds) {
  if (seconds == null) return null
  const s = Math.max(0, seconds)
  if (s < 3600) return t('posture:duration.minutes', { count: Math.max(1, Math.floor(s / 60)) })
  if (s < 48 * 3600) return t('posture:duration.hours', { count: Math.floor(s / 3600) })
  return t('posture:duration.days', { count: Math.floor(s / 86400) })
}

function unreadAvailability(t, state) {
  switch (state) {
    case 'tls_mismatch': return t('posture:phrase.tlsMismatch')
    case 'auth_failed': return t('posture:phrase.authFailed')
    case 'identity_changed': return t('posture:phrase.identityChanged')
    case 'unsupported': return t('posture:phrase.unsupported')
    case 'pending': return t('posture:phrase.pending')
    default: return t('posture:phrase.notRead')
  }
}

function caPhrase(t, code, p) {
  const days = num(p.days)
  if (days != null) return t('posture:phrase.caExpires', { count: days })
  const count = num(p.cas_expiring) ?? 1
  return code === 'ca_expiring_critical'
    ? t('posture:phrase.caWithin90', { count })
    : t('posture:phrase.caWithin365', { count })
}

function behindPhrase(t, p) {
  const behind = num(p.behind) ?? 0
  if (behind <= 1) return t('posture:phrase.versionAvailable', { current: p.current ?? '' })
  if (behind === 2) return t('posture:phrase.versionTwoBehind')
  return t('posture:phrase.versionBehind', { count: behind })
}

/**
 * The sentence of one judged dimension (`{verdict, code, params}`) at `now` (milliseconds): the one phrase set of
 * the console. `context` (the instance page): `instance` (key end, trust mode, version) and `archiveAt`.
 */
export function phrase(t, judged, now = Date.now(), context = {}) {
  if (!judged) return t('posture:phrase.notRead')
  const p = judged.params || {}
  switch (judged.code) {
    // availability
    case 'up': return num(p.nodes) ? t('posture:phrase.upNodes', { count: p.nodes }) : t('posture:phrase.up')
    case 'degraded': return t('posture:phrase.degraded')
    case 'maintenance': return t('posture:phrase.maintenance')
    case 'nodes_not_answering': {
      const nodes = num(p.nodes) ?? 0
      return t('posture:phrase.nodesNotAnswering', { count: Math.max(0, nodes - (num(p.answering_nodes) ?? 0)), nodes })
    }
    case 'safe_mode': return t('posture:phrase.safeMode')
    case 'down': {
      const age = shortAge(t, secondsSince(p.since, now))
      return age ? t('posture:phrase.down', { age }) : t('common:state.down')
    }
    case 'availability_not_read':
      if (p.state === 'unsupported' && context.instance?.version) return t('posture:phrase.unsupportedVersion', { version: context.instance.version })
      return unreadAvailability(t, p.state)
    case 'availability_stale': return num(p.age_seconds) != null ? t('posture:phrase.stale', { ago: agoText(t, p.age_seconds) }) : t('posture:phrase.notRead')
    case 'nodes_not_read': return t('posture:phrase.nodesNotRead')
    // console link
    case 'link_ok': {
      const end = context.instance?.key_expires_at ? Date.parse(context.instance.key_expires_at) : NaN
      if (Number.isNaN(end)) return t('posture:phrase.linkOk')
      const count = Math.max(0, Math.floor((end - now) / 86400000))
      return context.instance.trust_mode === 'pin' ? t('posture:phrase.linkOkDays', { count }) : t('posture:phrase.linkOkTrustedDays', { count })
    }
    case 'link_tls_mismatch': return t('posture:phrase.linkTlsMismatch')
    case 'link_auth_failed': return t('posture:phrase.linkAuthFailed')
    case 'link_identity_changed': return t('posture:phrase.linkIdentityChanged')
    case 'key_expires_soon': return t('posture:phrase.keyExpiresSoon', { count: num(p.days) ?? 0 })
    case 'tls_expires_soon': return t('posture:phrase.tlsExpiresSoon', { count: num(p.days) ?? 0 })
    case 'key_no_expiry': return t('posture:phrase.keyNoExpiry')
    case 'key_no_network': return t('posture:phrase.keyNoNetwork')
    case 'legacy_instance': return t('posture:phrase.legacyInstance')
    case 'key_not_read': return t('posture:phrase.keyNotRead')
    case 'tls_not_read': return t('posture:phrase.tlsNotRead')
    // expiry
    case 'ca_ok': return num(p.days) != null ? t('posture:phrase.caNext', { count: p.days }) : t('posture:phrase.caNoDate')
    case 'ca_expiring_warning':
    case 'ca_expiring_critical': return caPhrase(t, judged.code, p)
    case 'no_ca': return t('posture:phrase.noCa')
    case 'no_valid_ca': return t('posture:phrase.noValidCa')
    // backup
    case 'backup_not_scheduled': return t('posture:phrase.backupNotScheduled')
    case 'backup_failed': {
      const archive = secondsSince(context.archiveAt, now)
      if (archive != null) return t('posture:phrase.backupFailedArchive', { ago: hoursAgoText(t, archive / 3600) })
      const s = secondsSince(p.last_outcome_at, now)
      return s == null ? t('posture:phrase.backupFailed') : t('posture:phrase.backupFailedAgo', { ago: hoursAgoText(t, s / 3600) })
    }
    case 'backup_too_old': return t('posture:phrase.backupTooOld', { ago: hoursAgoText(t, p.age_hours), hours: p.objective_hours })
    case 'backup_ok': return t('posture:phrase.backupOk', { ago: hoursAgoText(t, p.age_hours) })
    case 'backup_no_archive_yet': return t('posture:phrase.backupNoArchiveYet', { hours: p.objective_hours })
    // version
    case 'version_current': return t('posture:phrase.versionCurrent')
    case 'version_ahead': return t('posture:phrase.versionAhead', { current: p.current ?? '' })
    case 'version_behind': return behindPhrase(t, p)
    case 'version_older_pre_release': return t('posture:phrase.versionAvailable', { current: p.current ?? '' })
    case 'version_older_major': return t('posture:phrase.versionOlderMajor', { current: p.current ?? '' })
    case 'version_unsupported': return t('posture:phrase.versionUnsupported')
    case 'version_unreadable': return t('posture:phrase.versionUnreadable')
    case 'version_no_reference': return t('posture:phrase.versionNoReference', { version: p.version ?? '' })
    // compliance
    case 'fips_active': return t('posture:phrase.fipsActive')
    case 'fips_inactive': return t('posture:phrase.fipsInactive')
    case 'fips_not_requested': return t('posture:phrase.fipsNotRequested')
    // not_read, *_not_read, revocation_not_read and any code this interface does not know
    default: return judged.verdict === 'unread' || !GLYPH[judged.verdict] ? t('posture:phrase.notRead') : t(VERDICT_LABEL[GLYPH[judged.verdict]])
  }
}

const instancePage = (line, section) => `/instances/${line.instance_id}${section ? `#${section}` : ''}`

const ACTIONS = {
  review: 'posture:action.review',
  backups: 'posture:action.backups',
  diagnose: 'posture:action.diagnose',
  renew: 'posture:action.renew',
  nodes: 'posture:action.nodes',
  expiry: 'posture:action.expiry',
  versions: 'posture:action.versions',
  open: 'posture:action.open',
}

/**
 * One line of the queue "To handle" ({instance_id, dimension, nature, verdict, params, since}) as the page shows
 * it: title, detail (or null), the action's name and where it leads (`review` true: the certificate review).
 */
export function cause(t, line, now = Date.now()) {
  const p = line.params || {}
  const judged = { verdict: line.verdict, code: line.nature, params: p }
  const act = (name, to, extra = {}) => ({ name, label: t(ACTIONS[name]), to, ...extra })
  const base = { title: phrase(t, judged, now), detail: null }
  switch (line.nature) {
    case 'link_tls_mismatch':
      return { title: t('posture:cause.tlsChanged'), detail: t('posture:cause.tlsChangedDetail'), action: act('review', instancePage(line), { review: true }) }
    case 'link_auth_failed':
      return { title: t('posture:phrase.authFailed'), detail: t('posture:phrase.linkAuthFailed'), action: act('diagnose', instancePage(line)) }
    case 'link_identity_changed':
      return { title: t('common:state.identity_changed'), detail: t('posture:cause.identityChangedDetail'), action: act('review', instancePage(line)) }
    case 'key_expires_soon':
      return { ...base, detail: t('posture:cause.keyExpiresDetail'), action: act('renew', instancePage(line, 'console-link')) }
    case 'key_no_expiry':
      return { ...base, detail: t('posture:cause.keyNoExpiryDetail'), action: act('open', instancePage(line, 'console-link')) }
    case 'key_no_network':
      return { ...base, detail: t('posture:cause.keyNoNetworkDetail'), action: act('open', instancePage(line, 'console-link')) }
    case 'tls_expires_soon':
      return { ...base, detail: t('posture:cause.tlsExpiresDetail'), action: act('open', instancePage(line, 'console-link')) }
    case 'legacy_instance':
      return { ...base, action: act('open', instancePage(line, 'console-link')) }
    case 'down': {
      const d = duration(t, secondsSince(p.since ?? line.since, now))
      return { title: d ? t('posture:cause.unreachable', { duration: d }) : t('common:state.down'), detail: t('posture:cause.unreachableDetail'), action: act('diagnose', instancePage(line)) }
    }
    case 'safe_mode': {
      const d = duration(t, secondsSince(p.since ?? line.since, now))
      return { title: d ? t('posture:cause.safeMode', { duration: d }) : t('posture:phrase.safeMode'), detail: null, action: act('diagnose', instancePage(line)) }
    }
    case 'degraded':
      return { title: t('posture:cause.degraded'), detail: null, action: act('diagnose', instancePage(line)) }
    case 'maintenance':
      return { title: t('posture:cause.maintenance'), detail: t('posture:cause.maintenanceDetail'), action: act('open', instancePage(line)) }
    case 'nodes_not_answering':
      return { ...base, detail: t('posture:cause.nodesDetail'), action: act('nodes', instancePage(line, 'nodes')) }
    case 'ca_expiring_critical':
    case 'ca_expiring_warning':
      return { ...base, detail: t('posture:cause.caExpiresDetail'), action: act('expiry', '/expiry') }
    case 'no_valid_ca':
      return { ...base, action: act('expiry', '/expiry') }
    case 'backup_failed':
      return { title: t('posture:cause.backupFailed'), detail: base.title, action: act('backups', '/backups') }
    case 'backup_too_old':
      return {
        title: t('posture:cause.backupTooOld', { duration: duration(t, (num(p.age_hours) ?? 0) * 3600) }),
        detail: t('posture:cause.objective', { hours: p.objective_hours }),
        action: act('backups', '/backups'),
      }
    case 'backup_no_archive_yet':
    case 'backup_not_scheduled':
      return { ...base, action: act('backups', '/backups') }
    case 'version_behind':
      return { title: behindPhrase(t, { ...p, behind: Math.max(2, num(p.behind) ?? 2) }), detail: t('posture:phrase.versionAvailable', { current: p.current ?? '' }), action: act('versions', '/versions') }
    case 'version_older_major':
      return { title: t('posture:cause.olderMajor', { version: p.version ?? '' }), detail: t('posture:phrase.versionAvailable', { current: p.current ?? '' }), action: act('versions', '/versions') }
    case 'version_unsupported':
      return { title: base.title, detail: t('posture:phrase.unsupported'), action: act('versions', '/versions') }
    case 'fips_inactive':
      return { ...base, action: act('open', instancePage(line)) }
    default: {
      const dim = DIMENSIONS[line.dimension]
      return {
        title: t('posture:cause.other', { dimension: dim ? t(dim.label) : line.dimension, verdict: t(VERDICT_LABEL[GLYPH[line.verdict] ?? 'na']) }),
        detail: null,
        action: act('open', instancePage(line)),
      }
    }
  }
}

/** Where a cell of the matrix leads: the fleet view of its dimension, else the instance's page. */
export function viewOf(dimension, instanceId) {
  switch (dimension) {
    case 'expiry': return '/expiry'
    case 'backup': return '/backups'
    case 'version': return '/versions'
    default: return `/instances/${instanceId}`
  }
}
