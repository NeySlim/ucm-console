// What the instance pages read of the API answers: verdicts, the kept state's blocks, nodes, groups.

// The posture engine's verdicts as the interface draws them (glyph and tint)
const VERDICT = { ok: 'ok', watch: 'warn', action: 'bad', unread: 'na' }
export const verdictOf = (value) => VERDICT[value] || 'na'

// No request reads these instances any more: what is shown is the last answer, with its age
export const KEPT_STATES = new Set(['down', 'auth_failed', 'tls_mismatch', 'identity_changed'])
export const ANSWERING = new Set(['up', 'degraded', 'maintenance', 'safe_mode'])

// Text that came from an instance is shown as text, and never longer than this
export const MAX_TEXT = 200
export const bounded = (value, max = MAX_TEXT) => {
  const s = typeof value === 'string' ? value : value == null ? '' : String(value)
  return s.length > max ? `${s.slice(0, max - 1)}…` : s
}

const block = (data, name) => (data && typeof data === 'object' && data[name] && typeof data[name] === 'object' ? data[name] : null)

/** The kept answer of a state view, or null when nothing was ever read. */
export const dataOf = (state) => (state && state.data && typeof state.data === 'object' ? state.data : null)

/**
 * The nodes of a cluster as the posture counts them (B8): a stopped node is a clean stop, out of `count` and
 * `late`; a stale one is late. null for a single node or when the nodes were not read.
 */
export function nodesOf(data) {
  const mode = block(data, 'mode')
  if (!mode || mode.ha !== true || !Array.isArray(mode.nodes)) return null
  const nodes = mode.nodes.filter((n) => n && typeof n === 'object')
  const counted = nodes.filter((n) => n.stopped !== true)
  return { nodes, answeredBy: typeof mode.node_id === 'string' ? mode.node_id : null, count: counted.length, late: counted.filter((n) => n.stale === true).length }
}

export const isHa = (data, instance) => {
  const mode = block(data, 'mode')
  return mode ? mode.ha === true : !!instance?.ha
}

/** "HA, 3 nodes", "HA, 3 nodes, 1 late" or "Single node". */
export function modeText(t, data, instance) {
  if (!isHa(data, instance)) return t('instances:mode.single')
  const nodes = nodesOf(data)
  if (!nodes) return t('instances:mode.haUnread')
  return nodes.late ? t('instances:fleet.haLate', { count: nodes.count, late: nodes.late }) : t('instances:mode.ha', { count: nodes.count })
}

/** The package family as UCM's mockup names it; an unknown family as the instance wrote it. */
export function familyText(t, family) {
  if (typeof family !== 'string' || !family) return null
  if (family === 'deb') return t('instances:family.deb')
  if (family === 'container') return t('instances:family.container')
  const rpm = family.match(/^rpm-el(\d{1,2})$/)
  if (rpm) return t('instances:family.rpmEl', { el: `EL ${rpm[1]}` })
  return bounded(family, 40)
}

const ENGINES = { postgresql: 'PostgreSQL', sqlite: 'SQLite', mysql: 'MySQL', mariadb: 'MariaDB' }

/** "PostgreSQL 16.4" from the kept answer; null when not read. */
export function databaseText(data) {
  const db = block(data, 'database')
  if (!db || typeof db.engine !== 'string') return null
  const engine = ENGINES[db.engine.toLowerCase()] || bounded(db.engine, 40)
  const version = typeof db.server_version === 'string' ? db.server_version.split('.').slice(0, 2).join('.') : ''
  return bounded(version ? `${engine} ${version}` : engine, 60)
}

export const familyOf = (data) => block(data, 'install')?.family ?? null
export const versionOf = (data, instance) => (typeof data?.version === 'string' ? data.version : instance?.version) || null

/** Seconds since `iso` at `now` (milliseconds); null when absent or unreadable. */
export function secondsSince(iso, now) {
  if (!iso) return null
  const at = new Date(iso).getTime()
  return Number.isNaN(at) ? null : Math.max(0, (now - at) / 1000)
}

/** "26 min", "2 h", "3 d": a length of time without "ago". */
export function durationText(t, seconds) {
  if (seconds == null || Number.isNaN(seconds)) return null
  const s = Math.max(0, Math.floor(seconds))
  if (s < 60) return t('instances:duration.seconds', { n: s })
  if (s < 3600) return t('instances:duration.minutes', { n: Math.floor(s / 60) })
  if (s < 48 * 3600) return t('instances:duration.hours', { n: Math.floor(s / 3600) })
  return t('instances:duration.days', { n: Math.round(s / 86400) })
}

// --- groups of the list ----------------------------------------------------------------------------------

export const GROUPINGS = ['env', 'client', 'flat']
const ENV_ORDER = ['production', 'staging', 'lab', 'edge']
const ENV_KEY = { production: 'instances:env.production', staging: 'instances:env.staging', lab: 'instances:env.lab', edge: 'instances:env.edge' }

const valueOf = (labels, key) => {
  const found = (labels || []).find((l) => typeof l === 'string' && l.startsWith(`${key}:`))
  return found ? found.slice(key.length + 1) : null
}

export const envOf = (instance) => valueOf(instance.labels, 'env')
export const envName = (t, env) => (ENV_KEY[env] ? t(ENV_KEY[env]) : env)

/**
 * The rows of the list in `grouping`: by the `env` or `client` label, each group as `{ group }` then its
 * instances in the server's order; an instance without the key goes to "Other", last. Flat: no group line.
 */
export function groupRows(t, instances, grouping) {
  if (grouping === 'flat') return instances
  const key = grouping === 'client' ? 'client' : 'env'
  const groups = new Map()
  const other = []
  for (const x of instances) {
    const v = valueOf(x.labels, key)
    if (v == null) other.push(x)
    else groups.set(v, [...(groups.get(v) || []), x])
  }
  const names = [...groups.keys()].sort((a, b) => {
    if (key !== 'env') return a.localeCompare(b)
    const ia = ENV_ORDER.indexOf(a)
    const ib = ENV_ORDER.indexOf(b)
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.localeCompare(b)
  })
  const rows = []
  for (const name of names) {
    const title = key === 'env' ? envName(t, name) : `client:${name}`
    rows.push({ group: `${title} · ${groups.get(name).length}` }, ...groups.get(name))
  }
  if (other.length) rows.push({ group: `${t('instances:list.other')} · ${other.length}` }, ...other)
  return rows
}
