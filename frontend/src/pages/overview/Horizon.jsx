import { Link } from 'react-router'
import { useTranslation } from 'react-i18next'
import { inDaysText, useNow } from '../../components/Ago.jsx'
import { VERDICT_LABEL } from '../../components/Verdict.jsx'
import { EXPIRY_THRESHOLDS, urgencyOf } from '../expiry/urgency.js'

// The kinds of expiry of the MVP, in the mockup's order (revocation waits for its data, INDEX choice 6)
const KINDS = [
  { kind: 'ca', label: 'posture:kind.ca', object: 'posture:object.ca' },
  { kind: 'console_key', label: 'posture:kind.console_key', object: 'posture:object.console_key' },
  { kind: 'tls_certificate', label: 'posture:kind.tls_certificate', object: 'posture:object.tls_certificate' },
]
const DAY = 86400000

const pct = (days, maxd) => `${(Math.min(Math.max(days, 0), maxd) / maxd) * 100}%`

function Ticks({ maxd, compact, now, language }) {
  const { t } = useTranslation()
  const out = [<span key="today" style={{ left: 0 }}>{t('overview:horizon.today')}</span>]
  if (maxd <= 90) {
    for (let d = maxd / 6; d <= maxd * 0.97; d += maxd / 6) {
      out.push(<span key={d} style={{ left: pct(d, maxd) }}>{t('overview:horizon.plusDays', { count: Math.round(d) })}</span>)
    }
    return out
  }
  const start = new Date(now)
  const months = Math.round(maxd / 30.4)
  for (let m = 1; m <= months; m += 1) {
    const d = new Date(start.getFullYear(), start.getMonth() + m, 1)
    const p = ((d.getTime() - now) / DAY / maxd) * 100
    if (p > (compact ? 12 : 7) && p < 97 && (!compact || m % 2 === 0)) {
      const name = d.toLocaleDateString(language, { month: 'short' }) + (d.getMonth() === 0 ? ` ${d.getFullYear()}` : '')
      out.push(<span key={m} style={{ left: `${p}%` }}>{name}</span>)
    }
  }
  return out
}

/**
 * The expiry horizon: one row per kind, each expiry a mark placed by its date, named (object, instance, when)
 * for the pointer and for the keyboard, and leading to its instance. `expiries`: GET /posture/expiry.
 */
export default function Horizon({ expiries, maxd = 365, compact = false, now: given }) {
  const { t, i18n } = useTranslation()
  const tick = useNow(60000)
  const now = given ?? tick
  const items = Array.isArray(expiries) ? expiries : []
  const language = i18n.resolvedLanguage || 'en'
  return (
    <>
      <div className="hz">
        {KINDS.map((k) => (
          <div className="hz-row" key={k.kind} data-kind={k.kind}>
            <div className="lab">{t(k.label)}</div>
            <div className="hz-track">
              <div className="hz-zone" style={{ width: pct((EXPIRY_THRESHOLDS[k.kind].bad ?? 0), maxd) }} />
              <div
                className="hz-zone w"
                style={{ left: pct((EXPIRY_THRESHOLDS[k.kind].bad ?? 0), maxd), width: `calc(${pct(EXPIRY_THRESHOLDS[k.kind].warn, maxd)} - ${pct((EXPIRY_THRESHOLDS[k.kind].bad ?? 0), maxd)})` }}
              />
              {items
                .filter((e) => e.kind === k.kind && Number.isFinite(e.days) && e.days <= maxd)
                .map((e) => {
                  const name = t('overview:horizon.mark', { object: t(k.object), instance: e.name, when: inDaysText(t, e.days) })
                  return (
                    <Link
                      key={`${e.instance_id}:${e.kind}`}
                      className={`hz-dot ${urgencyOf(e.kind, e.days)}`.trim()}
                      to={`/instances/${e.instance_id}`}
                      style={{ left: pct(e.days, maxd) }}
                      title={name}
                      aria-label={name}
                      data-days={e.days}
                    />
                  )
                })}
            </div>
          </div>
        ))}
        <div className="hz-axis">
          <div />
          <div className="hz-ticks"><Ticks maxd={maxd} compact={compact} now={now} language={language} /></div>
        </div>
      </div>
      <div className="legend hz-legend">
        <span><i className="hz-dot bad" />{t(VERDICT_LABEL.bad)}</span>
        <span><i className="hz-dot warn" />{t(VERDICT_LABEL.warn)}</span>
        <span><i className="hz-dot" />{t(VERDICT_LABEL.ok)}</span>
        {compact ? null : <span>{t('overview:horizon.hover')}</span>}
      </div>
    </>
  )
}
