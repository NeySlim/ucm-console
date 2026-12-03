import { Link } from 'react-router'
import { useTranslation } from 'react-i18next'
import { useNow } from '../../components/Ago.jsx'
import { VERDICT_LABEL } from '../../components/Verdict.jsx'
import { KINDS, objectText, whenText } from './lines.js'
import { EXPIRY_THRESHOLDS, urgencyOf } from './urgency.js'

const DAY = 86400000

function ticks(t, maxd, now, language) {
  const out = [{ left: 0, text: t('posture:horizon.today') }]
  if (maxd <= 90) {
    for (let d = maxd / 6; d <= maxd * 0.97; d += maxd / 6) out.push({ left: (d / maxd) * 100, text: t('posture:horizon.plusDays', { d: Math.round(d) }) })
    return out
  }
  const start = new Date(now)
  for (let m = 1; m <= 12; m += 1) {
    const at = new Date(start.getFullYear(), start.getMonth() + m, 1)
    const left = ((at - now) / DAY / maxd) * 100
    if (left > 7 && left < 97) {
      const month = at.toLocaleDateString(language, { month: 'short' })
      out.push({ left, text: at.getMonth() === 0 ? `${month} ${at.getFullYear()}` : month })
    }
  }
  return out
}

/**
 * The horizon of `maxd` days: one row per kind, a mark per line placed by its days left (a past end at today),
 * coloured by the thresholds of the verdicts of its kind; each mark opens its instance and names the object, the
 * instance and the date.
 */
export default function Horizon({ lines, maxd }) {
  const { t, i18n } = useTranslation()
  const now = useNow(60000)
  const pct = (d) => (Math.min(Math.max(d, 0), maxd) / maxd) * 100
  return (
    <>
      <div className="hz">
        {KINDS.map(([kind, name]) => (
          <div className="hz-row" key={kind} data-kind={kind}>
            <div className="lab">{t(name)}</div>
            <div className="hz-track">
              <div className="hz-zone" style={{ width: `${pct((EXPIRY_THRESHOLDS[kind].bad ?? 0))}%` }} />
              <div className="hz-zone w" style={{ left: `${pct((EXPIRY_THRESHOLDS[kind].bad ?? 0))}%`, width: `${pct(EXPIRY_THRESHOLDS[kind].warn) - pct((EXPIRY_THRESHOLDS[kind].bad ?? 0))}%` }} />
              {lines
                .filter((l) => l.kind === kind)
                .map((l) => {
                  const label = [objectText(t, l), l.name, whenText(t, l.days)].join(' · ')
                  return (
                    <Link key={`${l.instance_id}:${l.kind}`} className={`hz-dot ${urgencyOf(l.kind, l.days)}`.trim()} to={`/instances/${l.instance_id}`} style={{ left: `${pct(l.days)}%` }} title={label} aria-label={label} />
                  )
                })}
            </div>
          </div>
        ))}
        <div className="hz-axis">
          <div />
          <div className="hz-ticks" aria-hidden="true">
            {ticks(t, maxd, now, i18n.resolvedLanguage || 'en').map((k) => (
              <span key={k.left} style={{ left: `${k.left}%` }}>
                {k.text}
              </span>
            ))}
          </div>
        </div>
      </div>
      <div className="legend hz-legend">
        <span>
          <i className="hz-dot bad" />
          {t(VERDICT_LABEL.bad)}
        </span>
        <span>
          <i className="hz-dot warn" />
          {t(VERDICT_LABEL.warn)}
        </span>
        <span>
          <i className="hz-dot" />
          {t(VERDICT_LABEL.ok)}
        </span>
        <span>{t('posture:horizon.hover')}</span>
      </div>
      <p className="legend hz-note">
        {t('posture:expiry.thresholds', {
          caBad: EXPIRY_THRESHOLDS.ca.bad,
          caWarn: EXPIRY_THRESHOLDS.ca.warn,
          keyWarn: EXPIRY_THRESHOLDS.console_key.warn,
          tlsWarn: EXPIRY_THRESHOLDS.tls_certificate.warn,
        })}
      </p>
    </>
  )
}
