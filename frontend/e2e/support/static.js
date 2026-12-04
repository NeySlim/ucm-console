// The API of the static mode: the twelve instances of the console mockup, a session, the collector and enough
// posture for every page to draw, answered by Playwright; any other /api/v1 call is a 404 in the console's envelope.
const DOWN = new Set(['down', 'auth_failed', 'unsupported', 'tls_mismatch'])
export const FLEET = [
  ['prod', ['env:production', 'site:paris'], 'up'],
  ['eu', ['env:production', 'site:frankfurt', 'fips'], 'up'],
  ['root', ['env:production', 'tier:root'], 'up'],
  ['branch', ['env:production', 'site:lyon'], 'up'],
  ['cla', ['env:production', 'client:a'], 'tls_mismatch'],
  ['cladr', ['env:production', 'client:a', 'role:dr'], 'up'],
  ['clb', ['env:production', 'client:b', 'fips'], 'up'],
  ['staging', ['env:staging'], 'maintenance'],
  ['lab', ['env:lab'], 'degraded'],
  ['edge', ['env:edge', 'site:remote'], 'down'],
  ['partner', ['env:lab', 'partner'], 'auth_failed'],
  ['legacy', ['env:production', 'to-retire'], 'unsupported'],
]
export const SCOPE_LABELS = ['env:production', 'env:staging', 'env:lab', 'client:a', 'client:b', 'fips']
// no scope sent: the whole fleet, or a limited operator's whole scope (the union of its labels), as the server answers
let limitedTo = null
const inScope = (label) => FLEET.filter(([, labels]) => (label == null ? !limitedTo || labels.some((l) => limitedTo.includes(l)) : labels.includes(label)))

export function session({ state = 'active', role = 'console_admin', name = 'Dana Martin', wholeFleet = true, labels = SCOPE_LABELS, scope = true } = {}) {
  if (state !== 'active') return { state, csrf_token: null, idle_minutes: 30 }
  const answer = {
    state,
    operator: { id: 1, username: name.toLowerCase().replace(/\s+/g, '.'), display_name: name, role },
    scope: { whole_fleet: wholeFleet, instances: wholeFleet ? FLEET.length : FLEET.filter(([, ls]) => ls.some((l) => labels.includes(l))).length, labels: labels.map((l) => ({ name: l, instances: inScope(l).length })) },
    csrf_token: 'static-mode-token',
    idle_minutes: 30,
  }
  if (!scope) delete answer.scope
  return answer
}

export function collector(scope, { state = 'running', lastRoundSecondsAgo = 12 } = {}) {
  const fleet = inScope(scope)
  return {
    state,
    last_round_at: new Date(Date.now() - lastRoundSecondsAgo * 1000).toISOString(),
    period_seconds: 60,
    instances: { answering: fleet.filter(([, , s]) => !DOWN.has(s)).length, total: fleet.length },
  }
}

/** The inventory's list of the instances in `scope`, as GET /api/v1/instances gives it. */
export function instances(scope) {
  return inScope(scope).map(([id, labels], i) => ({ id: i + 1, name: id, url: `https://${id}.example.com`, labels, trust_mode: 'pin', has_key: true }))
}

// The posture of the static mode, read from the states above: enough for the overview to draw (the simulated
// fleet of the `fleet` mode is what the overview's own specs check)
const UNREAD = (state) => ({ verdict: 'unread', code: 'not_read', params: { state } })
function judged(state) {
  const up = !DOWN.has(state)
  const availability = { up: ['ok', 'up'], maintenance: ['watch', 'maintenance'], degraded: ['watch', 'degraded'], down: ['action', 'down'] }[state]
  return {
    availability: availability ? { verdict: availability[0], code: availability[1], params: {} } : { verdict: 'unread', code: 'availability_not_read', params: { state } },
    expiry: up ? { verdict: 'ok', code: 'ca_ok', params: { days: 400 } } : UNREAD(state),
    backup: up ? { verdict: 'ok', code: 'backup_ok', params: { age_hours: 5, objective_hours: 24 } } : UNREAD(state),
    version: up ? { verdict: 'ok', code: 'version_current', params: { version: '3.5', current: '3.5' } } : UNREAD(state),
    compliance: up ? { verdict: 'ok', code: 'fips_not_requested', params: {} } : UNREAD(state),
    link: { tls_mismatch: { verdict: 'action', code: 'link_tls_mismatch', params: {} }, auth_failed: { verdict: 'action', code: 'link_auth_failed', params: {} } }[state]
      ?? (up ? { verdict: 'ok', code: 'link_ok', params: {} } : { verdict: 'unread', code: 'link_not_read', params: { state } }),
  }
}
const RANK = { action: 3, watch: 2, unread: 1, ok: 0 }
const tally = (verdicts) => verdicts.reduce((out, v) => ({ ...out, [v]: out[v] + 1 }), { ok: 0, watch: 0, action: 0, unread: 0 })

/** GET /api/v1/posture/overview of `scope`, in the shape of B8. */
export function postureOverview(scope) {
  const rows = inScope(scope).map(([id, labels, state], i) => {
    const dimensions = judged(state)
    const worst = Object.values(dimensions).map((d) => d.verdict).sort((a, b) => RANK[b] - RANK[a])[0]
    return { instance_id: i + 1, name: id, labels, worst, dimensions }
  })
  const dims = ['availability', 'expiry', 'backup', 'version', 'compliance', 'link']
  const queue = rows.flatMap((r) => dims.filter((d) => ['action', 'watch'].includes(r.dimensions[d].verdict))
    .map((d) => ({ instance_id: r.instance_id, name: r.name, dimension: d, nature: r.dimensions[d].code, verdict: r.dimensions[d].verdict, params: {}, since: null })))
    .sort((a, b) => RANK[b.verdict] - RANK[a.verdict])
  return {
    dimensions: dims,
    tiles: {
      instances: rows.length, by_worst: tally(rows.map((r) => r.worst)),
      by_dimension: Object.fromEntries(dims.map((d) => [d, tally(rows.map((r) => r.dimensions[d].verdict))])),
      queue_actions: queue.filter((l) => l.verdict === 'action').length, queue_watches: queue.filter((l) => l.verdict === 'watch').length,
    },
    queue,
    matrix: rows,
    horizon: [30, 90, 365].map((days) => ({ days, entries: 0 })),
    versions: { current: { stable: { version: '3.5', source: 'announced', instance_id: null, name: null } }, ...versionCounts(rows) },
  }
}

// the versions read at the last poll (a version not judged runs none read), the others apart; 3.5 is current
function versionCounts(rows) {
  const counts = new Map()
  for (const r of rows) {
    const { verdict, params } = r.dimensions.version
    const version = verdict === 'unread' ? null : params.version ?? '3.5'
    counts.set(version, (counts.get(version) ?? 0) + 1)
  }
  const distribution = [...counts].map(([version, instances]) => ({ version, instances }))
  const read = rows.length - (counts.get(null) ?? 0)
  return { distribution, on_current: counts.get('3.5') ?? 0, read, unread: rows.length - read }
}

/** GET /api/v1/instances/<id>/state of the instance `id` of the whole fleet: read a minute ago, answered when it is up. */
export function instanceState(id) {
  const entry = FLEET[id - 1]
  if (!entry) return null
  const up = !DOWN.has(entry[2])
  const at = new Date(Date.now() - 60000).toISOString()
  return { state: entry[2], cause: up ? 'ok' : 'down', since: null, last_poll_at: at, last_answer_at: up ? at : null, fresh: up, failures: up ? 0 : 1, data: null }
}

const OBJECTIVE = { backup_max_age_hours: 24, label: null }
const counts = (rows, key) => rows.reduce((out, r) => ({ ...out, [r[key]]: (out[r[key]] ?? 0) + 1 }), {})

/** GET /api/v1/posture/backups of `scope`, from the backup dimension of the overview above. */
export function postureBackups(scope) {
  const rows = postureOverview(scope).matrix.map(({ instance_id, name, dimensions: { backup } }) => {
    const read = backup.verdict !== 'unread'
    return {
      instance_id, name, verdict: backup.verdict, code: backup.code, params: backup.params, scheduled: read ? true : null,
      last_archive_at: read ? new Date(Date.now() - 5 * 3600000).toISOString() : null, last_outcome: read ? 'ok' : null, objective: OBJECTIVE,
    }
  })
  return { backups: rows, by_verdict: { ...tally([]), ...counts(rows, 'verdict') }, by_code: counts(rows, 'code') }
}

/** GET /api/v1/posture/versions of `scope`, from the version dimension of the overview above. */
export function postureVersions(scope) {
  const overview = postureOverview(scope)
  const versions = overview.matrix.map(({ instance_id, name, dimensions: { version } }) => ({
    instance_id, name, version: version.params.version ?? null, channel: version.params.version ? 'stable' : null, verdict: version.verdict,
    code: version.code, params: version.params, package: null, database: null,
  }))
  const { current, ...counts } = overview.versions
  return { current, flagged: [], versions, ...counts }
}

/** GET /api/v1/reports of `role` and a preview with its head only (the fleet mode checks the figures). */
export function reportCatalogue(role) {
  const natures = ['fleet_posture', 'expiry_forecast', 'backup_evidence', 'release_currency', ...(role === 'console_admin' ? ['console_activity'] : [])]
  return { reports: natures.map((nature) => ({ nature, title: nature, description: '' })), formats: ['pdf', 'csv'], default_period: '2026-11', language: 'en' }
}
export function reportPreview(nature, scope) {
  const count = inScope(scope).length
  const header = [['Scope', scope ?? 'Whole fleet'], ['Period', '2026-11-01 to 2026-11-30'], ['Instances', count], ['Produced by', 'Dana Martin'],
    ['Produced on', '2026-12-03 09:00 UTC'], ['Console version', '0.1.0']].map(([label, value]) => ({ label, value }))
  return { nature, title: nature, description: '', language: 'en', formats: ['pdf', 'csv'], header, sections: [] }
}

/** Answers /api/v1 on `page` (or a browser context) for an operator of `role`; `scope: false` and
 * `collector: false` leave out the session's scope and the collector route. */
export async function staticApi(target, options = {}) {
  await target.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname.replace(/^\/api\/v1/, '')
    const json = (status, body) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
    limitedTo = options.wholeFleet === false ? (options.labels ?? SCOPE_LABELS) : null
    if (path === '/auth/session') return json(200, { data: session(options) })
    if (path === '/collector' && options.collector !== false) return json(200, { data: collector(url.searchParams.get('scope'), options.collector) })
    if (path === '/auth/logout') return json(200, { data: null })
    if (path === '/account/backup-codes') return json(200, { data: { remaining: 10 } })
    if (path === '/instances') return json(200, { data: { instances: instances(url.searchParams.get('scope')), total: inScope(url.searchParams.get('scope')).length } })
    if (path === '/posture/overview') return json(200, { data: postureOverview(url.searchParams.get('scope')) })
    if (path === '/posture/expiry') return json(200, { data: { horizon: 365, expiries: [] } })
    if (path === '/posture/backups') return json(200, { data: postureBackups(url.searchParams.get('scope')) })
    if (path === '/posture/versions') return json(200, { data: postureVersions(url.searchParams.get('scope')) })
    if (path === '/objectives') return json(200, { data: { default_hours: OBJECTIVE.backup_max_age_hours, objectives: [] } })
    // no alert in the static mode: the rail shows no count, the alerts page its empty state
    if (path === '/alerts') return json(200, { data: { alerts: [] } })
    if (path === '/alerts/count') return json(200, { data: { total: 0, by_severity: { action: 0, watch: 0 } } })
    const stateOf = /^\/instances\/(\d+)\/state$/.exec(path)
    if (stateOf && instanceState(Number(stateOf[1]))) return json(200, { data: instanceState(Number(stateOf[1])) })
    if (path === '/settings') return json(200, { data: {} })
    if (path === '/account/sessions') return json(200, { data: [{ id: 's1', state: 'active', created_at: 1764763200, last_seen: Math.floor(Date.now() / 1000), address: '192.0.2.10', user_agent: 'Chromium', current: true }] })
    if (path === '/operators') return json(200, { data: [] })
    if (path === '/audit') return json(200, { data: { entries: [], total: 0, page: 1, per_page: 50 } })
    if (path === '/reports') return json(200, { data: reportCatalogue(options.role ?? 'console_admin') })
    const report = path.match(/^\/reports\/([a-z_]+)\/preview$/)
    if (report) return json(200, { data: reportPreview(report[1], url.searchParams.get('scope')) })
    return json(404, { error: { code: 'not_found', message: 'Not found.' } })
  })
}
