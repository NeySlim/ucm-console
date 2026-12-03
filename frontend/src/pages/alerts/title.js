import { VERDICT_LABEL } from '../../components/Verdict.jsx'
import { DIMENSIONS, cause } from '../overview/posture.js'

// An alert holds codes and instants only (docs/ALERTS.md): its title is the cause's sentence of the one phrase
// set, with the parameters of the live cause in the queue "To handle" when there is one.

/** B9's severity to the glyph: an unknown one reads as not read, never as in order. */
export const SEVERITY_GLYPH = { action: 'bad', watch: 'warn' }
export const glyphOf = (severity) => SEVERITY_GLYPH[severity] ?? 'na'

// natures whose sentence takes no parameter: titled alike with or without their line of the queue
const WITHOUT_PARAMS = new Set([
  'link_tls_mismatch', 'link_auth_failed', 'link_identity_changed', 'key_no_expiry', 'key_no_network', 'legacy_instance',
  'down', 'safe_mode', 'degraded', 'maintenance', 'no_ca', 'no_valid_ca', 'backup_failed', 'backup_not_scheduled',
  'version_unsupported', 'fips_inactive',
])

/** The line of `queue` that is the live cause of `alert`, or null (a closed alert has none). */
export function lineOf(alert, queue) {
  if (alert.state === 'closed') return null
  return queue.find((l) => l.instance_id === alert.instance_id && l.nature === alert.nature) ?? null
}

/** Whether `alert`, without its `line`, can only be titled by its dimension and severity. */
export const shortened = (alert, line) => !line && !WITHOUT_PARAMS.has(alert.nature)

/** The title of `alert`: its cause's sentence, else (parameters unknown) its dimension and severity. */
export function alertTitle(t, alert, line, now) {
  if (line) return cause(t, line, now).title
  if (!shortened(alert, line)) {
    return cause(t, { instance_id: alert.instance_id, dimension: alert.dimension, nature: alert.nature, verdict: alert.severity, params: {}, since: null }, now).title
  }
  const dim = DIMENSIONS[alert.dimension]
  return t('posture:cause.other', { dimension: dim ? t(dim.label) : String(alert.dimension ?? ''), verdict: t(VERDICT_LABEL[glyphOf(alert.severity)]) })
}
