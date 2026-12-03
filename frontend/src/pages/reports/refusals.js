// What the server refuses on a report: a label outside the operator's scope, a report of another role.
const REFUSALS = {
  unknown_scope: 'reports:refused.scope',
  forbidden: 'reports:refused.role',
}

/** The words of a refusal, or null when the error is not one (no answer, a fault of the console). */
export const refusalKey = (error) => REFUSALS[error?.code] ?? null
