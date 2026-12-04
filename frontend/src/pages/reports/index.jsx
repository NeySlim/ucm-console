import { useCallback, useEffect, useId, useState } from 'react'
import { useSearchParams } from 'react-router'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import EmptyState from '../../components/EmptyState.jsx'
import Icon from '../../components/Icon.jsx'
import PageHeader from '../../components/PageHeader.jsx'
import { useScope } from '../../scope/index.js'
import { DESCRIPTION, FORMATS, TITLE, offered } from './catalog.js'
import { downloadReport, reportParams } from './download.js'
import { chosenPeriod, defaultPeriod, monthName, months } from './period.js'
import Preview from './Preview.jsx'
import Refusal from './Refusal.jsx'
import '../../styles/views.css'
import './reports.css'

const FORMAT_LABEL = { pdf: 'reports:downloadPdf', csv: 'reports:downloadCsv' }

/** A GET kept with the request it answers: an answer to an earlier choice is never shown for the current one. */
function useHeldGet(key, load) {
  const [held, setHeld] = useState({ key: null, status: 'loading', data: null, error: null })
  const run = useCallback(() => {
    if (key === null) return undefined
    let live = true
    load().then(
      (data) => live && setHeld({ key, status: 'ready', data, error: null }),
      (error) => live && setHeld({ key, status: 'error', data: null, error }),
    )
    return () => {
      live = false
    }
    // `key` names everything `load` reads
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  useEffect(() => run(), [run])
  return [held.key === key ? held : { key, status: 'loading', data: null, error: null }, run]
}

/** The scope a report covers, as the selector names it: one label, the whole fleet, or the operator's labels. */
function scopeName(t, scope, options) {
  if (scope) return scope
  if (options.wholeFleet) return t('shell:wholeFleet')
  return options.labels.map((l) => l.name).join(', ')
}

function ReportCard({ nature, chosen, onChoose, onDownload, busy, failure }) {
  const { t } = useTranslation()
  const titleId = useId()
  return (
    <div className={`rcard${chosen ? ' on' : ''}`} data-report={nature} role="group" aria-labelledby={titleId}>
      <button type="button" className="rcard-pick" aria-pressed={chosen} onClick={() => onChoose(nature)}>
        <b id={titleId}>{t(TITLE[nature])}</b>
      </button>
      <p>{t(DESCRIPTION[nature])}</p>
      <div className="rcard-acts">
        {FORMATS.map((format) => (
          <button
            key={format}
            type="button"
            className="btn sm"
            aria-label={t(FORMAT_LABEL[format])}
            disabled={busy !== null}
            aria-busy={busy === format ? 'true' : undefined}
            onClick={() => onDownload(nature, format)}
          >
            {format === 'pdf' ? <Icon name="download" /> : null}
            {format.toUpperCase()}
          </button>
        ))}
      </div>
      {failure ? <Refusal error={failure} nature={nature} /> : null}
    </div>
  )
}

/** Reports: choose one, a scope (the rail's) and a month, see what it will say, download it as PDF or CSV. */
export default function Reports() {
  const { t, i18n } = useTranslation()
  const lang = i18n.resolvedLanguage || 'en'
  const { scope, options } = useScope()
  const [params, setParams] = useSearchParams()
  const periodId = useId()

  const [catalogue, reloadCatalogue] = useHeldGet(lang, () => api.get('/reports', { query: { lang }, scope: false }))
  const natures = catalogue.status === 'ready' ? offered(catalogue.data) : []
  const asked = params.get('kind')
  const nature = natures.includes(asked) ? asked : (natures[0] ?? null)
  const fallback = catalogue.status === 'ready' ? defaultPeriod(catalogue.data) : null
  const period = fallback ? chosenPeriod(params.get('period'), fallback, nature) : null

  const choice = { scope, period, lang }
  const previewKey = nature && period ? JSON.stringify([nature, period, lang, scope]) : null
  const [preview, reloadPreview] = useHeldGet(previewKey, () =>
    api.get(`/reports/${encodeURIComponent(nature)}/preview`, { query: reportParams(choice), scope: false }),
  )

  const [busy, setBusy] = useState(null)
  // a refusal is kept with the scope it answered: another scope chosen in the rail drops it
  const [failure, setFailure] = useState(null)
  if (failure && failure.scope !== scope) setFailure(null)
  const choose = (key, value) => {
    setFailure(null)
    setParams((p) => {
      const out = new URLSearchParams(p)
      out.set(key, value)
      return out
    }, { replace: true })
  }
  const download = async (which, format) => {
    setFailure(null)
    setBusy({ nature: which, format })
    try {
      await downloadReport(which, format, choice)
    } catch (error) {
      setFailure({ nature: which, error, scope })
    } finally {
      setBusy(null)
    }
  }

  return (
    <>
      <PageHeader
        title={t('reports:title')}
        lead={t('reports:lead')}
        actions={
          period ? (
            <label className="rp-period" htmlFor={periodId}>
              <span>{t('reports:period')}</span>
              <select id={periodId} className="ui-control is-filter" value={period} onChange={(e) => choose('period', e.target.value)}>
                {months(fallback, nature).map((m) => (
                  <option key={m} value={m}>
                    {monthName(m, lang)}
                  </option>
                ))}
              </select>
            </label>
          ) : null
        }
      />
      {catalogue.status === 'loading' ? <EmptyState>{t('common:loading')}</EmptyState> : null}
      {catalogue.status === 'error' ? (
        <EmptyState role="alert" actions={<button type="button" className="btn" onClick={reloadCatalogue}>{t('posture:views.retry')}</button>}>
          {t('common:loadError')}
        </EmptyState>
      ) : null}
      {catalogue.status === 'ready' && nature ? (
        <div className="grid g2 rp-grid">
          <div className="rcards" data-card="reports">
            {natures.map((n) => (
              <ReportCard
                key={n}
                nature={n}
                chosen={n === nature}
                onChoose={(value) => choose('kind', value)}
                onDownload={download}
                busy={busy?.nature === n ? busy.format : busy ? 'other' : null}
                failure={failure?.nature === n ? failure.error : null}
              />
            ))}
          </div>
          <Preview nature={nature} period={period} scopeText={scopeName(t, scope, options)} state={preview} onRetry={reloadPreview} />
        </div>
      ) : null}
    </>
  )
}
