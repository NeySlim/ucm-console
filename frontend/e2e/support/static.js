// The API of the static mode: the twelve instances of the console mockup, a session and the collector,
// answered by Playwright; any other /api/v1 call is a 404 in the console's envelope.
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
const inScope = (label) => FLEET.filter(([, labels]) => label == null || labels.includes(label))

export function session({ state = 'active', role = 'console_admin', name = 'Dana Martin', wholeFleet = true, labels = SCOPE_LABELS, scope = true } = {}) {
  if (state !== 'active') return { state, csrf_token: null, idle_minutes: 30 }
  const answer = {
    state,
    operator: { id: 1, username: name.toLowerCase().replace(/\s+/g, '.'), display_name: name, role },
    scope: { whole_fleet: wholeFleet, instances: FLEET.length, labels: labels.map((l) => ({ name: l, instances: inScope(l).length })) },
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

/** Answers /api/v1 on `page` (or a browser context) for an operator of `role`; `scope: false` and
 * `collector: false` leave out the session's scope and the collector route. */
export async function staticApi(target, options = {}) {
  await target.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname.replace(/^\/api\/v1/, '')
    const json = (status, body) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
    if (path === '/auth/session') return json(200, { data: session(options) })
    if (path === '/collector' && options.collector !== false) return json(200, { data: collector(url.searchParams.get('scope'), options.collector) })
    if (path === '/auth/logout') return json(200, { data: null })
    if (path === '/account/backup-codes') return json(200, { data: { remaining: 10 } })
    if (path === '/instances') return json(200, { data: { instances: instances(url.searchParams.get('scope')), total: inScope(url.searchParams.get('scope')).length } })
    if (path === '/settings') return json(200, { data: {} })
    if (path === '/account/sessions') return json(200, { data: [{ id: 's1', state: 'active', created_at: 1764763200, last_seen: Math.floor(Date.now() / 1000), address: '192.0.2.10', user_agent: 'Chromium', current: true }] })
    if (path === '/operators') return json(200, { data: [] })
    if (path === '/audit') return json(200, { data: { entries: [], total: 0, page: 1, per_page: 50 } })
    return json(404, { error: { code: 'not_found', message: 'Not found.' } })
  })
}
