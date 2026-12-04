import { useTranslation } from 'react-i18next'
import Card from '../../components/Card.jsx'
import EmptyState from '../../components/EmptyState.jsx'
import { PREVIEW_TITLE } from './catalog.js'
import { instancesOf, measuresOf, versionOf } from './measures.js'
import { monthName } from './period.js'
import Refusal from './Refusal.jsx'
import { refusalKey } from './refusals.js'

const ABSENT = '–'

function dateText(iso, language) {
  const at = new Date(`${iso.slice(0, 10)}T00:00:00Z`)
  if (Number.isNaN(at.getTime())) return iso
  const parts = new Intl.DateTimeFormat(language === 'en' ? 'en-GB' : language, { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }).formatToParts(at)
  // French writes the first day of a month as an ordinal
  return parts.map((p) => (p.type === 'day' && language === 'fr' && p.value === '1' ? '1er' : p.value)).join('')
}

function valueText(value, language) {
  if (value === null || value === undefined) return ABSENT
  const n = new Intl.NumberFormat(language)
  if (typeof value === 'number') return n.format(value)
  if (typeof value === 'object' && 'part' in value) return `${n.format(value.part)} / ${n.format(value.whole)}`
  if (typeof value === 'object' && 'date' in value) return dateText(value.date, language)
  return String(value)
}

/**
 * The preview of the chosen report: its title, the line of its scope and period, its measures and the foot.
 * `state`: { status: loading | error | ready, data, error }; `scopeText`: the scope as the selector names it.
 */
export default function Preview({ nature, period, scopeText, state, onRetry }) {
  const { t, i18n } = useTranslation()
  const language = i18n.resolvedLanguage || 'en'
  let body
  if (state.status === 'loading') body = <EmptyState>{t('common:loading')}</EmptyState>
  else if (state.status === 'error') {
    body = refusalKey(state.error, nature) ? (
      <Refusal error={state.error} nature={nature} />
    ) : (
      <EmptyState role="alert" actions={<button type="button" className="btn" onClick={onRetry}>{t('posture:views.retry')}</button>}>
        {t('common:loadError')}
      </EmptyState>
    )
  } else {
    const view = state.data
    const count = instancesOf(view) ?? 0
    // console activity counts the console's own entries: a scope without instance still has them
    const empty = count === 0 && nature !== 'console_activity'
    const version = versionOf(view)
    // a scope the selector does not name (a list of instances) reads as the file writes it
    const scopeLine = scopeText || String(view?.header?.[0]?.value ?? '')
    body = (
      <div className="doc" data-nature={nature}>
        <h4>{t(PREVIEW_TITLE[nature])}</h4>
        <div data-line="scope">{t('reports:preview.scopeLine', { scope: scopeLine, period: monthName(period, language), count })}</div>
        <hr />
        {empty ? (
          <p className="rp-empty">{t('posture:views.noInstance')}</p>
        ) : (
          <table>
            <tbody>
              {measuresOf(view, t).map((m) => (
                <tr key={m.key} data-measure={m.key}>
                  <td>{m.label}</td>
                  <td className={typeof m.value === 'string' ? 'txt' : 'num'}>{valueText(m.value, language)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {version ? (
          <>
            <hr />
            {/* console activity reads no instance state: its foot names the audit log instead */}
            <div className="rp-foot">{t(nature === 'console_activity' ? 'reports:preview.generatedActivity' : 'reports:preview.generated', { version })}</div>
          </>
        ) : null}
      </div>
    )
  }
  return (
    <Card title={t('reports:preview.title')} data-card="preview" aria-busy={state.status === 'loading' ? 'true' : undefined}>
      {body}
    </Card>
  )
}
