// Answers of the inventory routes for the tests of this zone (never imported by the interface).

export const FINGERPRINT = 'a73d0e11'.repeat(8)
export const PIN = '4e81c07a'.repeat(8)
export const NEW_PIN = '9b2c55d0'.repeat(8)
export const KEY = 'ucm_ak_0123456789abcdefghijklmnopqrstuv'

export const CERTIFICATE = {
  fingerprint: FINGERPRINT,
  public_key_sha256: PIN,
  subject: 'CN=pki2.branch.example.net',
  issuer: 'CN=pki2.branch.example.net',
  not_before: '2026-06-01T00:00:00+00:00',
  not_after: '2027-06-01T00:00:00+00:00',
  trusted_by_system: false,
  untrusted_reason: 'self-signed certificate',
}

export const INSTANCE = {
  id: 7,
  name: 'Branch office 2',
  url: 'https://pki2.branch.example.net',
  labels: ['production'],
  trust_mode: 'pin',
  has_key: true,
  key_prefix: 'ucm_ak_01234',
  key_scopes: ['read:instance'],
  key_networks: null,
  key_expires_at: '2027-06-01T10:00:00Z',
  instance_id: '4e81aa00c07a',
  generation: 'recent',
  version: '3.5',
  ha: false,
  public_key_sha256: PIN,
  fingerprint: FINGERPRINT,
  ca_pem: null,
}

const json = (status, body) => new Response(body == null ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

export const refusal = (status, code, extra = {}) => [status, { error: { code, message: 'Refused.', ...extra } }]

/**
 * A fetch whose answers are `routes['METHOD /path']` (path without /api/v1): an [status, body] pair, or a
 * function of the call giving one. Calls are kept in `calls` with their method, path, headers and body.
 */
export function server(routes = {}) {
  const calls = []
  const fetch = async (url, init = {}) => {
    const path = new URL(String(url), 'http://console.test').pathname.replace(/^\/api\/v1/, '')
    const call = { method: init.method || 'GET', path, headers: init.headers || {}, body: init.body ? JSON.parse(init.body) : undefined }
    calls.push(call)
    const answer = routes[`${call.method} ${path}`]
    const [status, body] = typeof answer === 'function' ? answer(call) : answer ?? [404, { error: { code: 'not_found', message: 'Not found.' } }]
    return json(status, body)
  }
  fetch.calls = calls
  return fetch
}
