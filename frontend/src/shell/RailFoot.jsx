import { useTranslation } from 'react-i18next'
import { agoText, useNow } from '../components/Ago.jsx'

const LED = { running: '', late: ' warn', stopped: ' bad' }

/** The collector at the foot of the rail: running, late or stopped, its last round and period; the version. */
export default function RailFoot({ collector, now, version }) {
  const { t } = useTranslation()
  const tick = useNow(5000)
  const state = collector?.state
  const at = collector?.last_round_at ? Date.parse(collector.last_round_at) : NaN
  const ago = Number.isNaN(at) ? t('common:time.never') : agoText(t, ((now ?? tick) - at) / 1000)
  const period = Number.isFinite(collector?.period_seconds) ? collector.period_seconds : null
  let headline = null
  if (state === 'running') headline = t('shell:collectorRunning')
  else if (state === 'late') headline = t('shell:collectorLate', { ago })
  else if (state === 'stopped') headline = t('shell:collectorStopped')
  return (
    <div className="rail-foot">
      {headline ? (
        <>
          <div className="live" data-collector={state}>
            <span className={`led${LED[state]}`} aria-hidden="true" />
            {headline}
          </div>
          {state === 'running' ? (
            // the line breaks at the middle dot only, never between a count and its unit
            <div>
              <span className="keep">{t('shell:lastRound', { ago })}</span>
              {period != null ? <>{' · '}<span className="keep">{t('shell:every', { seconds: period })}</span></> : null}
            </div>
          ) : null}
          {state === 'stopped' ? <div>{t('shell:lastRound', { ago })}</div> : null}
        </>
      ) : null}
      <div>{t('shell:version', { version })}</div>
    </div>
  )
}
