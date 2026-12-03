import { inDaysText } from '../../components/Ago.jsx'

// How an expiry line of GET /posture/expiry reads: its kind, its object, when it ends and how urgent that is.

/** The kinds of the MVP, in the mockup's order, with their row name. */
export const KINDS = [
  ['ca', 'posture:expiry.kindCa'],
  ['console_key', 'posture:expiry.kindKey'],
  ['tls_certificate', 'posture:expiry.kindTls'],
]

/** The object of an expiry line: a CA is never named, the contract gives a date and counts only. */
export function objectText(t, line) {
  if (line.kind === 'ca') return t('posture:expiry.objectCa', { d: line.days })
  if (line.kind === 'console_key') return t('posture:expiry.objectKey')
  return t('posture:expiry.objectTls')
}

/** When a line expires: "in 9 d", "today", or how long ago a past end was. */
export function whenText(t, days) {
  return days < 0 ? t('common:time.daysAgo', { d: -days }) : inDaysText(t, days)
}

export const urgency = (days) => (days < 30 ? 'bad' : days < 90 ? 'warn' : '')
