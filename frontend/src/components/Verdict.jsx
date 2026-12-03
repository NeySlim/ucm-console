import { useTranslation } from 'react-i18next'
import Icon from './Icon.jsx'
import { VERDICT_GLYPH } from './icons.js'

export const VERDICTS = ['ok', 'warn', 'bad', 'na']
export const VERDICT_LABEL = {
  ok: 'common:verdict.ok',
  warn: 'common:verdict.warn',
  bad: 'common:verdict.bad',
  na: 'common:verdict.na',
}

const known = (value) => (VERDICTS.includes(value) ? value : 'na')

/** A verdict as a pill: glyph and sentence (the verdict's name when no sentence is given). */
export default function Verdict({ value, children }) {
  const { t } = useTranslation()
  const v = known(value)
  return (
    <span className={`pill s-${v}`} data-verdict={v}>
      <Icon name={VERDICT_GLYPH[v]} data-glyph={VERDICT_GLYPH[v]} />
      <span>{children ?? t(VERDICT_LABEL[v])}</span>
    </span>
  )
}

/** A verdict as the mockup's square: glyph on its tint, the sentence as its accessible name and tooltip. */
export function VerdictMark({ value, label }) {
  const { t } = useTranslation()
  const v = known(value)
  const sentence = label ?? t(VERDICT_LABEL[v])
  return (
    <span className={`st s-${v}`} role="img" aria-label={sentence} title={sentence} data-verdict={v}>
      <Icon name={VERDICT_GLYPH[v]} data-glyph={VERDICT_GLYPH[v]} />
    </span>
  )
}
