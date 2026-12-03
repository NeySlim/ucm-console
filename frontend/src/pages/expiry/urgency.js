// The verdicts' thresholds of each kind of expiry, in days (backend posture/rules.py): under `bad` an action,
// under `warn` a watch; `bad: null` is a kind the engine never makes an action, even expired (engine.py).
// The horizons and the table of Expiry colour their marks with them, nothing else.
export const EXPIRY_THRESHOLDS = {
  ca: { bad: 90, warn: 365 },
  console_key: { bad: null, warn: 14 },
  tls_certificate: { bad: null, warn: 45 },
}

/** 'bad', 'warn' or '' for an expiry of `kind` in `days` days. */
export function urgencyOf(kind, days) {
  const limits = EXPIRY_THRESHOLDS[kind]
  if (!limits || !Number.isFinite(days)) return ''
  if (limits.bad != null && days < limits.bad) return 'bad'
  return days < limits.warn ? 'warn' : ''
}
