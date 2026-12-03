import { ApiError } from '../api/client.js'

// What the sign-in pages need of the API's answers: where to go next, and which message a refusal reads.

/** The page asked for in `next`, if it is a path of this console; else the overview. */
export function safeNext(next) {
  const value = typeof next === 'string' ? next : ''
  // a browser drops tab, CR and LF from a URL: '/\t/host' would become '//host'
  if (/\s/.test(value) || [...value].some((c) => c.charCodeAt(0) < 0x20 || c.charCodeAt(0) === 0x7f)) return '/overview'
  if (!value.startsWith('/') || value.startsWith('//') || value.includes('\\')) return '/overview'
  if (value === '/' || value === '/sign-in' || value.startsWith('/sign-in/') || value.startsWith('/sign-in?')) return '/overview'
  return value
}

/** The step a session state opens on the sign-in page. */
export function stepOf(data) {
  const state = data?.state
  const username = typeof data?.username === 'string' ? data.username : ''
  if (state === 'active') return { name: 'done' }
  if (state === 'second_factor') return { name: 'secondFactor', username }
  if (state === 'enrollment') {
    return { name: 'enroll', username, mustChange: !!data.must_change_password, enrolled: !!data.second_factor_enrolled }
  }
  return { name: 'login', expired: state === 'expired' }
}

/** True when the console never answered: no response at all, or a gateway that could not reach it. */
export function unreachable(error) {
  return !(error instanceof ApiError) || error.status >= 500
}

/** The refusal of a sign-in step as { key, params }; every refusal of a password reads the same. */
export function refusalOf(error) {
  if (unreachable(error)) return { key: 'auth:login.network' }
  if (error.status === 429) return { key: 'auth:login.locked', params: { minutes: lockMinutes(error) } }
  if (error.status === 403 && error.code === 'network_not_allowed') return { key: 'auth:login.notAllowed' }
  if (error.status === 403 && error.code === 'disabled') return { key: 'auth:login.disabled' }
  return { key: 'auth:login.refused' }
}

export function lockMinutes(error) {
  const seconds = Number.isFinite(error?.retryAfter) ? error.retryAfter : 60
  return Math.max(1, Math.ceil(seconds / 60))
}

/** The codes as a text file the browser downloads; nothing is kept once the link is gone. */
export function downloadCodes(codes, filename = 'ucm-console-backup-codes.txt') {
  const blob = new Blob([`${codes.join('\n')}\n`], { type: 'text/plain' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 0)
}
