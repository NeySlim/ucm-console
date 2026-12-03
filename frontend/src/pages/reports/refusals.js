// What the server refuses on a report: a label outside the operator's scope, a report of another role, or any
// other refusal (4xx). Only console activity is reserved to administrators; a role refused elsewhere is the policy's.
const ADMIN_ONLY = new Set(['console_activity'])

/** The words of a refusal of `nature`, or null when the error is not one (no answer, a fault of the console). */
export function refusalKey(error, nature) {
  if (error?.code === 'unknown_scope') return 'reports:refused.scope'
  if (error?.code === 'forbidden' && ADMIN_ONLY.has(nature)) return 'reports:refused.role'
  const status = Number(error?.status)
  return status >= 400 && status < 500 ? 'reports:refused.other' : null
}
