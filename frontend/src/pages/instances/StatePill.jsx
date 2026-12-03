import { useTranslation } from 'react-i18next'
import Icon from '../../components/Icon.jsx'
import { STATES } from '../../components/StateBadge.jsx'
import { VERDICT_GLYPH } from '../../components/icons.js'

/** The state of an instance as the mockup's pill: tinted, glyph and name; an unknown state reads as not read. */
export default function StatePill({ state }) {
  const { t } = useTranslation()
  const [tone, key] = STATES[state] || ['na', 'common:verdict.na']
  return (
    <span className={`pill s-${tone}`} data-state={state}>
      <Icon name={VERDICT_GLYPH[tone]} data-glyph={VERDICT_GLYPH[tone]} />
      <span>{t(key)}</span>
    </span>
  )
}
