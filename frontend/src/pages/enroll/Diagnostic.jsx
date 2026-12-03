import { useTranslation } from 'react-i18next'
import Icon from '../../components/Icon.jsx'
import { DIAG_ACTION, DIAG_TEXT, isBlocking } from './diagnostics.js'

/**
 * The band of a diagnostic (`.diag` of the screens): glyph, the text of its code with its parameters, and, for a
 * changed certificate or identity, the button that opens its review. Text only: parameters are never markup.
 */
export default function Diagnostic({ issue, onReview }) {
  const { t } = useTranslation()
  if (!issue) return null
  const text = issue.code ? t(issue.text || DIAG_TEXT[issue.code] || DIAG_TEXT.failed, issue.params || { code: issue.code }) : t(issue.message)
  const action = issue.code ? DIAG_ACTION[issue.code] : null
  return (
    <div className="ui-notice is-bad diag" role="alert" data-diag={issue.code || issue.field} data-blocking={isBlocking(issue) || undefined}>
      <Icon name="x" />
      <div className="diag-text">
        <p>{text}</p>
        {action && onReview ? (
          <button type="button" className="btn sm" onClick={onReview}>
            {t(action)}
          </button>
        ) : null}
      </div>
    </div>
  )
}

/** A line of the checks: verdict glyph and its sentence (✓ read, ⚠ warning, ◷ an expiry to come). */
export function CheckLine({ tone, children }) {
  const glyph = { ok: 'check', warn: 'alert', info: 'clock' }[tone] || 'minus'
  return (
    <li className={`check-line t-${tone === 'info' ? 'na' : tone}`} data-tone={tone}>
      <span className={`st s-${tone === 'info' ? 'na' : tone}`} aria-hidden="true">
        <Icon name={glyph} />
      </span>
      <span>{children}</span>
    </li>
  )
}
