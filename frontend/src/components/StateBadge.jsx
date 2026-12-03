import { useTranslation } from 'react-i18next'
import Icon from './Icon.jsx'
import { VERDICT_GLYPH } from './icons.js'

// The ten states of an instance (collector): tone, and the key of its name
export const STATES = {
  up: ['ok', 'common:state.up'],
  degraded: ['warn', 'common:state.degraded'],
  maintenance: ['warn', 'common:state.maintenance'],
  safe_mode: ['bad', 'common:state.safe_mode'],
  down: ['bad', 'common:state.down'],
  auth_failed: ['bad', 'common:state.auth_failed'],
  tls_mismatch: ['bad', 'common:state.tls_mismatch'],
  identity_changed: ['bad', 'common:state.identity_changed'],
  unsupported: ['na', 'common:state.unsupported'],
  pending: ['na', 'common:state.pending'],
}

/** The state of an instance: glyph of its tone and its name; an unknown state reads as not read. */
export default function StateBadge({ state }) {
  const { t } = useTranslation()
  const [tone, key] = STATES[state] || ['na', 'common:verdict.na']
  return (
    <span className={`pill t-${tone}`} data-state={state}>
      <Icon name={VERDICT_GLYPH[tone]} data-glyph={VERDICT_GLYPH[tone]} />
      <span>{t(key)}</span>
    </span>
  )
}
