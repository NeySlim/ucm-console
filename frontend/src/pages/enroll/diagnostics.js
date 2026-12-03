import { ApiError } from '../../api/client.js'
import { isStepUpRefusal, stepUpLockMinutes } from '../../auth/stepup.js'

// One text per typed diagnostic (instance client, enrolment): keys written out so check:i18n sees each one.
export const DIAG_TEXT = {
  down: 'enroll:diag.down',
  timeout: 'enroll:diag.timeout',
  connect: 'enroll:diag.connect',
  tlsUntrusted: 'enroll:diag.tlsUntrusted',
  tlsMismatch: 'enroll:diag.tlsMismatch',
  identity: 'enroll:diag.identity',
  401: 'enroll:diag.401',
  '403network': 'enroll:diag.403network',
  '403allowlist': 'enroll:diag.403allowlist',
  503: 'enroll:diag.503',
  redirect: 'enroll:diag.redirect',
  noRoute: 'enroll:diag.noRoute',
  schema: 'enroll:diag.schema',
  tooLarge: 'enroll:diag.tooLarge',
  invalid: 'enroll:diag.invalid',
  forbiddenAddress: 'enroll:diag.forbiddenAddress',
  keyTooWide: 'enroll:diag.keyTooWide',
  keyNotFound: 'enroll:diag.keyNotFound',
  duplicate: 'enroll:diag.duplicate',
  keyMissingScope: 'enroll:diag.keyMissingScope',
  keyMissing: 'enroll:diag.keyMissing',
  identityMismatch: 'enroll:diag.identityMismatch',
  changed: 'enroll:diag.changed',
  failed: 'enroll:diag.failed',
}

// The texts that name the console's address, without it when no address is set
const NO_ADDRESS_TEXT = { '403network': 'enroll:diag.403networkNoAddress', '403allowlist': 'enroll:diag.403allowlistNoAddress' }

// What a diagnostic offers to do next: the review of what changed
export const DIAG_ACTION = { tlsMismatch: 'enroll:diag.tlsReview', identity: 'enroll:diag.identityReview' }

// These stop the add until the operator changes what caused them (the key, or the address)
export const BLOCKING = new Set(['keyTooWide', 'duplicate', 'forbiddenAddress'])

export const isBlocking = (issue) => Boolean(issue && BLOCKING.has(issue.code))

// The server's codes that are not themselves a diagnostic, and the one they read as
const ALIAS = { identity_changed: 'identity', identity_mismatch: 'identityMismatch', key_missing: 'keyMissing' }
// Refusals of a form field: the field and its message, at the step that holds the field
const FIELD = {
  invalid_url: { field: 'url', message: 'enroll:add.urlInvalid', step: 1 },
  invalid_label: { field: 'labels', message: 'enroll:add.labelsInvalid', step: 1 },
  invalid_key: { field: 'key', message: 'enroll:add.keyFormat', step: 3 },
  invalid_trust: { field: 'caPem', message: 'enroll:add.caInvalid', step: 2 },
  fingerprintMismatch: { field: 'confirm', message: 'enroll:add.fingerprintChanged', step: 2 },
  fingerprint_required: { field: 'confirm', message: 'enroll:add.confirmMissing', step: 2 },
}
// The step of the add wizard that corrects a diagnostic; the rest stay on the step of the key
const STEP = { duplicate: 1, forbiddenAddress: 1, redirect: 1, tlsUntrusted: 2 }

const list = (value) => (Array.isArray(value) ? value.filter((s) => typeof s === 'string').join(', ') : '')

function size(bytes) {
  const n = Number(bytes)
  if (!Number.isFinite(n) || n <= 0) return ''
  return n >= 1048576 ? `${Math.round(n / 1048576)} MiB` : `${Math.max(1, Math.round(n / 1024))} KiB`
}

/**
 * An error of the API as the interface tells it: `{ code, params }` of a diagnostic, or `{ field, message }` of a
 * form field, with the wizard step that corrects it. `context`: { address, url, since } the text may need.
 */
export function issueOf(error, context = {}) {
  if (!(error instanceof ApiError)) return { code: 'failed', params: { code: 'network' }, step: 3 }
  const extra = error.extra || {}
  if (FIELD[error.code]) return { ...FIELD[error.code], code: error.code, certificate: extra.certificate }
  const code = ALIAS[error.code] || error.code
  if (!DIAG_TEXT[code]) return { code: 'failed', params: { code: String(error.code).slice(0, 40) }, step: 3 }
  const p = extra.params && typeof extra.params === 'object' ? extra.params : {}
  const params = {
    address: context.address ?? '',
    url: p.url ?? context.url ?? '',
    reason: p.reason ?? '',
    seconds: p.seconds ?? '',
    location: p.location ?? '',
    schema: p.schema ?? '',
    size: size(p.size),
    since: context.since ?? '',
    scopes: list(extra.scopes),
  }
  if (code === 'duplicate') Object.assign(params, { name: extra.instance?.name ?? '', url: extra.instance?.url ?? '' })
  const out = { code, params, step: STEP[code] ?? 3 }
  if (!params.address && NO_ADDRESS_TEXT[code]) out.text = NO_ADDRESS_TEXT[code]
  if (code === 'identity') out.ids = { known: extra.known ?? null, reported: extra.reported ?? null }
  return out
}

/** A refused or locked fresh code, as the message of the code field; null for any other error. */
export function codeRefusal(error) {
  const minutes = stepUpLockMinutes(error)
  if (minutes) return { key: 'auth:login.locked', params: { minutes } }
  return isStepUpRefusal(error) ? 'auth:stepup.refused' : null
}
