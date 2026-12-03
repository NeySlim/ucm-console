import { ApiError } from '../api/client.js'

/** True for the refusal of a step-up: the code was missing or wrong, and the server changed nothing. */
export function isStepUpRefusal(error) {
  return error instanceof ApiError && error.status === 403 && error.code === 'fresh_code_required'
}

/** Minutes before a step-up may be tried again while sign-in is locked, 0 for any other error. */
export function stepUpLockMinutes(error) {
  if (!(error instanceof ApiError) || error.status !== 429 || error.code !== 'locked') return 0
  return Math.max(1, Math.ceil((Number(error.retryAfter) || 60) / 60))
}
