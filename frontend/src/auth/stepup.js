import { ApiError } from '../api/client.js'

/** True for the refusal of a step-up: the code was missing or wrong, and the server changed nothing. */
export function isStepUpRefusal(error) {
  return error instanceof ApiError && error.status === 403 && error.code === 'fresh_code_required'
}
