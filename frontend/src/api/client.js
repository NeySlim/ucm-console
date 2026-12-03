import { currentScope } from '../scope/store.js'

// Every call of the interface goes through here: /api/v1 prefix, scope parameter, CSRF token on writes,
// {"data": …} unwrapped, {"error": {code, message}} thrown as ApiError, 401 sent back to sign-in
// (except on the sign-in routes).
export const API_ROOT = '/api/v1'
export const CSRF_HEADER = 'X-CSRF-Token'
export const FRESH_CODE_HEADER = 'X-Fresh-Code'
export const SIGN_IN_PATH = '/sign-in'
const SAFE = new Set(['GET', 'HEAD', 'OPTIONS'])

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message || code || `HTTP ${status}`)
    this.name = 'ApiError'
    this.status = status
    this.code = code || 'error'
    this.extra = {}
  }
}

let csrfToken = null

/** The token bound to the session (given by the session route, or by any answer's X-CSRF-Token header). */
export function setCsrfToken(token) {
  csrfToken = typeof token === 'string' && token ? token : null
}

// One redirect per page: the first wins, a later 'expired' only upgrades a plain one, so parallel 401s
// (session_expired goes to the first request only) never drop the reason.
let redirected = { page: null, reason: null }
// A page restored from the back-forward cache is live again: its next 401 must redirect.
if (typeof window !== 'undefined') {
  window.addEventListener('pageshow', (event) => {
    if (event.persisted) redirected = { page: null, reason: null }
  })
}

/** Forgets the redirection sent (a new page starts without one; tests start each case afresh). */
export function resetSignInRedirect() {
  redirected = { page: null, reason: null }
}

/** reason 'expired': the server cleared the expired cookie, so only the address can tell sign-in. */
export function redirectToSignIn(reason) {
  const page = window.location
  const { pathname, search } = page
  if (pathname === SIGN_IN_PATH || pathname.startsWith(`${SIGN_IN_PATH}/`)) return
  if (redirected.page === page && (redirected.reason === 'expired' || reason !== 'expired')) return
  redirected = { page, reason: reason === 'expired' ? 'expired' : null }
  const next = `${pathname}${search}`
  const params = []
  if (next.startsWith('/') && !next.startsWith('//') && next !== '/') params.push(`next=${encodeURIComponent(next)}`)
  if (reason === 'expired') params.push('reason=expired')
  window.location.assign(`${SIGN_IN_PATH}${params.length ? `?${params.join('&')}` : ''}`)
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

// A 401 of a sign-in route (refused, no_pending_sign_in, not_enrolling) is an answer for the sign-in page.
const SIGN_IN_ROUTE = /^\/?auth\/(login|second-factor|enroll)(\/|$)/

/**
 * options: query (object), body (JSON), scope (default true: add the chosen scope),
 * signInOn401 (default true, false on the sign-in routes), freshCode (the code of a step-up), signal.
 * Gives the response when it is a success; a refusal is thrown as ApiError.
 */
async function exchange(method, path, options, accept) {
  const { query, body, scope = true, signInOn401 = !SIGN_IN_ROUTE.test(path), freshCode, signal } = options
  const verb = method.toUpperCase()
  const headers = { Accept: accept }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (!SAFE.has(verb) && csrfToken) headers[CSRF_HEADER] = csrfToken
  if (typeof freshCode === 'string' && freshCode.trim()) headers[FRESH_CODE_HEADER] = freshCode.trim()
  const res = await fetch(buildUrl(path, query, scope), {
    method: verb,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: 'same-origin',
    signal,
  })
  const fresh = res.headers.get(CSRF_HEADER)
  if (fresh) setCsrfToken(fresh)
  if (res.ok) return res
  const payload = await readBody(res)
  const err = payload && typeof payload.error === 'object' && payload.error ? payload.error : {}
  if (res.status === 401 && signInOn401) redirectToSignIn(err.code === 'session_expired' ? 'expired' : undefined)
  const failure = new ApiError(res.status, err.code, err.message)
  // a 429 tells how long to wait, in seconds
  if (Number.isFinite(err.retry_after)) failure.retryAfter = err.retry_after
  // what a refusal names besides its code (params, scopes, instance, certificate), for its diagnostic
  const { code: _code, message: _message, retry_after: _retry, ...extra } = err
  failure.extra = extra
  throw failure
}

/** A call answered by JSON: options as exchange(); gives `data` of the answer. */
export async function request(method, path, options = {}) {
  const payload = await readBody(await exchange(method, path, options, 'application/json'))
  return payload && Object.prototype.hasOwnProperty.call(payload, 'data') ? payload.data : null
}

// the name of an attachment, kept to plain characters (the server names its files `<nature>-<month>.<format>`)
function attachmentName(disposition) {
  const found = /(?:^|;)\s*filename="([^"]*)"/i.exec(disposition || '')
  return found && /^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$/.test(found[1]) ? found[1] : null
}

/** A call answered by a file (a report): options as exchange(); gives `{ blob, name }`, the name from the server. */
export async function requestFile(method, path, options = {}) {
  const res = await exchange(method, path, options, '*/*')
  return { blob: await res.blob(), name: attachmentName(res.headers.get('Content-Disposition')) }
}

export const api = {
  get: (path, options) => request('GET', path, options),
  post: (path, body, options) => request('POST', path, { ...options, body }),
  put: (path, body, options) => request('PUT', path, { ...options, body }),
  patch: (path, body, options) => request('PATCH', path, { ...options, body }),
  delete: (path, options) => request('DELETE', path, options),
}
