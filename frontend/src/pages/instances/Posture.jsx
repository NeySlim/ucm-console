import { useTranslation } from 'react-i18next'
import Card from '../../components/Card.jsx'
import { VerdictMark } from '../../components/Verdict.jsx'
import { DIMENSION_NAME, DIMENSIONS, sentence, toneOf } from './posture.js'

/** The posture of one instance: the six dimensions of the MVP, each with its glyph and its sentence. */
export default function Posture({ posture, instance, state, now }) {
  const { t } = useTranslation()
  const dims = posture?.dimensions || {}
  return (
    <Card title={t('instances:posture.title')} foot={t('instances:posture.foot')} flush data-card="posture">
      <ul className="dims">
        {DIMENSIONS.map((d) => {
          const finding = dims[d] || { verdict: 'unread', code: 'not_read', params: {} }
          const tone = toneOf(finding)
          const text = sentence(t, finding, { instance, state, now })
          return (
            <li key={d} data-dimension={d} data-code={finding.code}>
              <VerdictMark value={tone} />
              <b>{t(DIMENSION_NAME[d])}</b>
              <span className={tone === 'ok' || tone === 'na' ? 'muted' : ''}>{text}</span>
            </li>
          )
        })}
      </ul>
    </Card>
  )
}
