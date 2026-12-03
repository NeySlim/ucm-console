import { currentScope } from '../scope/store.js'

// Every call of the interface goes through here: /api/v1 prefix, scope parameter, CSRF token on writes,
// {"data": …} unwrapped, {"error": {code, message}} thrown as ApiError, 401 sent back to sign-in.
export const API_ROOT = '/api/v1'
export const CSRF_HEADER = 'X-CSRF-Token'
export const SIGN_IN_PATH = '/sign-in'
const SAFE = new Set(['GET', 'HEAD', 'OPTIONS'])

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message || code || `HTTP ${status}`)
    this.name = 'ApiError'
    this.status = status
    this.code = code || 'error'
  }
}

let csrfToken = null

/** The token bound to the session (given by the session route, or by any answer's X-CSRF-Token header). */
export function setCsrfToken(token) {
  csrfToken = typeof token === 'string' && token ? token : null
}

export function redirectToSignIn() {
  const { pathname, search } = window.location
  if (pathname === SIGN_IN_PATH || pathname.startsWith(`${SIGN_IN_PATH}/`)) return
  const next = `${pathname}${search}`
  const query = next.startsWith('/') && !next.startsWith('//') && next !== '/' ? `?next=${encodeURIComponent(next)}` : ''
  window.location.assign(`${SIGN_IN_PATH}${query}`)
}

function buildUrl(path, query, scoped) {
  const params = new URLSearchParams()
  for (const [k, v] of Object.entries(query || {})) {
    if (v !== undefined && v !== null) params.set(k, String(v))
  }
  const scope = scoped ? currentScope() : null
  if (scope !== null && !params.has('scope')) params.set('scope', scope)
  const qs = params.toString()
  return `${API_ROOT}${path.startsWith('/') ? path : `/${path}`}${qs ? `?${qs}` : ''}`
}

async function readBody(res) {
  const type = res.headers.get('Content-Type') || ''
  if (!type.includes('json')) return null
  try {
    return await res.json()
  } catch {
    return null
  }
}

/**
 * options: query (object), body (JSON), scope (default true: add the chosen scope),
 * signInOn401 (default true), signal.
 */
export async function request(method, path, options = {}) {
  const { query, body, scope = true, signInOn401 = true, signal } = options
  const verb = method.toUpperCase()
  const headers = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (!SAFE.has(verb) && csrfToken) headers[CSRF_HEADER] = csrfToken
  const res = await fetch(buildUrl(path, query, scope), {
    method: verb,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: 'same-origin',
    signal,
  })
  const fresh = res.headers.get(CSRF_HEADER)
  if (fresh) setCsrfToken(fresh)
  const payload = await readBody(res)
  if (res.status === 401 && signInOn401) redirectToSignIn()
  if (!res.ok) {
    const err = payload && typeof payload.error === 'object' && payload.error ? payload.error : {}
    throw new ApiError(res.status, err.code, err.message)
  }
  return payload && Object.prototype.hasOwnProperty.call(payload, 'data') ? payload.data : null
}

export const api = {
  get: (path, options) => request('GET', path, options),
  post: (path, body, options) => request('POST', path, { ...options, body }),
  put: (path, body, options) => request('PUT', path, { ...options, body }),
  patch: (path, body, options) => request('PATCH', path, { ...options, body }),
  delete: (path, options) => request('DELETE', path, options),
}
