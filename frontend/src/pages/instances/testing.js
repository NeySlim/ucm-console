// Answers of the inventory, collector and posture routes for the tests of this zone (never imported by the
// interface). Times are relative to NOW, the moment the tests load.

export const NOW = Date.now()
export const iso = (secondsAgo) => new Date(NOW - secondsAgo * 1000).toISOString()
export const PIN = '4e81c07a'.repeat(8)
export const KEY = 'ucm_ak_0123456789abcdefghijklmnopqrstuv'

export function instance(id, name, labels, extra = {}) {
  return {
    id,
    name,
    url: `https://${name.toLowerCase().replace(/[^a-z]+/g, '-')}.example.com`,
    labels,
    trust_mode: 'pin',
    has_key: true,
    key_prefix: 'ucm_ak_01234',
    key_scopes: ['read:instance', 'write:backups'],
    key_networks: ['192.0.2.10/32'],
    key_expires_at: new Date(NOW + 200 * 86400000).toISOString(),
    instance_id: `9f3c2a7e41d84b06a1c5e0d2b7f86c${String(id).padStart(2, '0')}`,
    generation: 'recent',
    version: '3.5',
    ha: false,
    public_key_sha256: PIN,
    fingerprint: 'a73d0e11'.repeat(8),
    ca_pem: null,
    ...extra,
  }
}

export function answer(extra = {}) {
  return {
    schema_version: 1,
    instance_id: '9f3c2a7e41d84b06a1c5e0d2b7f86c31',
    version: '3.5',
    update_channel: 'stable',
    install: { family: 'deb' },
    mode: { ha: false, node_id: null, nodes: null },
    database: { engine: 'postgresql', server_version: '16.4.2' },
    health: { status: 'ok', checks: { database: { status: 'ok' }, filesystem: { status: 'ok' } }, maintenance: null },
    fips: { requested: false, active: false },
    ...extra,
  }
}

export function stateView(name = 'up', extra = {}) {
  const answering = ['up', 'degraded', 'maintenance', 'safe_mode'].includes(name)
  return {
    state: name,
    cause: 'ok',
    detail: null,
    since: iso(3600),
    last_poll_at: iso(12),
    last_answer_at: answering ? iso(12) : iso(26 * 60),
    age_seconds: answering ? 12 : 26 * 60,
    fresh: answering,
    failures: 0,
    certificate_expires_at: null,
    identity: 'confirmed',
    suspended: false,
    data: answer(),
    key: { checked_at: iso(600), flags: [] },
    ...extra,
  }
}

export const finding = (verdict, code, params = {}) => ({ verdict, code, params })

export function postureOf(id, dims = {}) {
  return {
    instance_id: id,
    worst: 'ok',
    dimensions: {
      availability: finding('ok', 'up'),
      expiry: finding('ok', 'ca_ok', { days: 210 }),
      revocation: finding('unread', 'revocation_not_read'),
      backup: finding('watch', 'backup_too_old', { age_hours: 26, objective_hours: 24 }),
      version: finding('ok', 'version_current', { version: '3.5', current: '3.5', behind: 0 }),
      compliance: finding('ok', 'fips_not_requested'),
      link: finding('ok', 'link_ok'),
      ...dims,
    },
    causes: [],
  }
}

const json = (status, body, headers = {}) => new Response(body == null ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } })

/**
 * A fetch whose answers are `routes['METHOD /path']` (path without /api/v1, no query): an [status, body, headers]
 * triple, or a function of the call giving one. Calls are kept with their method, path and query.
 */
export function server(routes = {}) {
  const calls = []
  const fetch = async (url, init = {}) => {
    const u = new URL(String(url), 'http://console.test')
    const path = u.pathname.replace(/^\/api\/v1/, '')
    const call = { method: init.method || 'GET', path, query: Object.fromEntries(u.searchParams), headers: init.headers || {} }
    calls.push(call)
    const route = routes[`${call.method} ${path}`]
    const [status, body, headers] = typeof route === 'function' ? route(call) : route ?? [404, { error: { code: 'not_found', message: 'Not found.' } }]
    return json(status, body, headers)
  }
  fetch.calls = calls
  return fetch
}

export const ok = (data) => [200, { data }]
