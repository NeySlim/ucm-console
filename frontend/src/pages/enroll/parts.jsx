import { Fragment } from 'react'
import { useTranslation } from 'react-i18next'
import PasswordInput from '../../auth/PasswordInput.jsx'
import Field from '../../components/Field.jsx'
import Verdict from '../../components/Verdict.jsx'
import { CheckLine } from './Diagnostic.jsx'
import { formatDate, formatFingerprint } from './format.js'

const message = (t, m) => (!m ? null : typeof m === 'string' ? t(m) : t(m.key, m.params))

/** A SHA-256 in full, pairs joined by colons; a line may break after a colon only, never inside a pair. */
export function Fingerprint({ hex }) {
  const pairs = formatFingerprint(hex).split(':')
  return pairs.map((p, i) => (
    <Fragment key={i}>
      {i ? ':' : ''}
      {i ? <wbr /> : null}
      {p}
    </Fragment>
  ))
}

/** The certificate an instance presents: fingerprint in full, subject, issuer, validity, as plain text. */
export function CertificateView({ certificate }) {
  const { t, i18n } = useTranslation()
  if (!certificate) return null
  const lang = i18n.resolvedLanguage || i18n.language
  return (
    <div className="cert-view">
      <dl className="kv">
        <dt>{t('enroll:add.certFingerprint')}</dt>
        <dd className="mono fp" data-fingerprint><Fingerprint hex={certificate.fingerprint} /></dd>
        <dt>{t('enroll:add.certSubject')}</dt>
        <dd className="mono">{certificate.subject}</dd>
        <dt>{t('enroll:add.certIssuer')}</dt>
        <dd className="mono">{certificate.issuer}</dd>
        <dt>{t('enroll:add.certValidity')}</dt>
        <dd>{t('enroll:add.certValidityValue', { from: formatDate(certificate.not_before, lang), to: formatDate(certificate.not_after, lang) })}</dd>
      </dl>
      <p className="cert-trust">
        {certificate.trusted_by_system ? (
          <Verdict value="ok">{t('enroll:add.certSystemTrusted')}</Verdict>
        ) : (
          <Verdict value="warn">{t('enroll:add.certSelfSigned')}</Verdict>
        )}
      </p>
    </div>
  )
}

const MODES = [
  ['pin', 'enroll:add.trustPinned', 'enroll:add.trustPinnedDesc'],
  ['ca', 'enroll:add.trustCa', 'enroll:add.trustCaDesc'],
  ['system', 'enroll:add.trustSystem', 'enroll:add.trustSystemDesc'],
]

/** The trust mode, pinned key first; the system CAs only when they trust the certificate; a CA opens its PEM. */
export function TrustChoice({ value, onChange, systemTrusted, caPem, onCaPem, caError }) {
  const { t } = useTranslation()
  return (
    <fieldset className="trust-choice">
      <legend className="ui-label">{t('enroll:add.trustChoice')}</legend>
      {MODES.map(([mode, label, desc]) => {
        const disabled = mode === 'system' && !systemTrusted
        return (
          <label key={mode} className={`ui-check-line has-desc${disabled ? ' is-disabled' : ''}`}>
            <input type="radio" name="trust-mode" value={mode} checked={value === mode} disabled={disabled} onChange={() => onChange(mode)} />
            <span className="ui-check-text">
              <span>{t(label)}</span>
              <small>{t(desc)}</small>
            </span>
          </label>
        )
      })}
      {value === 'ca' ? (
        <Field label={t('enroll:add.caPem')} error={message(t, caError)}>
          <textarea className="ui-control mono" name="ca-pem" rows={6} spellCheck={false} value={caPem} onChange={(e) => onCaPem(e.target.value)} />
        </Field>
      ) : null}
    </fieldset>
  )
}

/** The explicit gesture on the fingerprint shown in full: a box no one ticked for the operator. */
export function ConfirmFingerprint({ checked, onChange, error }) {
  const { t } = useTranslation()
  return (
    <div className="confirm-fp">
      <label className="ui-check-line">
        <input type="checkbox" name="fingerprint-confirmed" checked={checked} onChange={(e) => onChange(e.target.checked)} />
        <span>{t('enroll:add.confirmFp')}</span>
      </label>
      {error ? (
        <p className="ui-error" role="alert">{message(t, error)}</p>
      ) : checked ? null : (
        <p className="ui-help">{t('enroll:add.confirmMissing')}</p>
      )}
    </div>
  )
}

/** The API key: a password field the browser neither fills nor keeps ("off" is ignored on password fields,
 * "new-password" is not); the value lives in the caller's state only. */
export function KeyField({ value, onChange, error }) {
  const { t } = useTranslation()
  return (
    <Field label={t('enroll:add.key')} hint={t('enroll:add.keyHint')} error={message(t, error)}>
      <PasswordInput name="api-key" className="ui-control mono" autoComplete="new-password" value={value} onChange={(e) => onChange(e.target.value)} />
    </Field>
  )
}

/** The fresh code in the dialog that confirms the action (no second dialog). */
export function CodeField({ value, onChange, error, lead }) {
  const { t } = useTranslation()
  return (
    <div className="stepup">
      <p className="muted">{lead || t('auth:stepup.lead')}</p>
      <Field label={t('auth:stepup.code')} error={message(t, error)}>
        <input name="fresh-code" type="text" className="ui-control mono" inputMode="numeric" autoComplete="one-time-code" autoCapitalize="off" spellCheck={false} value={value} onChange={(e) => onChange(e.target.value)} />
      </Field>
    </div>
  )
}

const EXPIRY_NOTICE_DAYS = 14

/** What the console read of an instance and its key, then each warning: none of them stops the add. */
export function Checks({ instance, warnings = [], address }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.resolvedLanguage || i18n.language
  const codes = new Set(warnings.map((w) => w?.code))
  const soon = warnings.find((w) => w?.code === 'key_expires_soon')
  const lines = []
  if (instance?.instance_id) {
    lines.push(['ok', 'found', t('enroll:add.found', {
      version: instance.version ? `UCM ${instance.version}` : 'UCM',
      mode: t(instance.ha ? 'enroll:add.modeCluster' : 'enroll:add.modeSingle'),
      id: instance.instance_id,
    })])
  }
  if (Array.isArray(instance?.key_scopes)) lines.push(['ok', 'scopes', t('enroll:add.scopesOk', { scopes: instance.key_scopes.join(', ') })])
  if (codes.has('read_settings')) lines.push(['warn', 'read_settings', t('enroll:add.warnSettings')])
  if (codes.has('key_no_network')) lines.push(['warn', 'key_no_network', address ? t('enroll:add.warnNoNetwork', { address }) : t('enroll:add.warnNoNetworkNoAddress')])
  if (codes.has('key_no_expiry')) lines.push(['warn', 'key_no_expiry', t('enroll:add.warnNoExpiry')])
  const expires = soon?.expires_at || instance?.key_expires_at
  if (expires && !codes.has('key_no_expiry')) {
    lines.push([soon ? 'warn' : 'info', 'key_expiry', t('enroll:add.warnExpiry', { date: formatDate(expires, lang), days: EXPIRY_NOTICE_DAYS })])
  }
  if (codes.has('legacy_instance')) lines.push(['warn', 'legacy_instance', t('enroll:add.warnLegacy')])
  if (codes.has('ha_trusted_proxies')) lines.push(['warn', 'ha_trusted_proxies', t('enroll:add.warnCluster')])
  return (
    <ul className="checks">
      {lines.map(([tone, key, text]) => (
        <CheckLine key={key} tone={tone}>{text}</CheckLine>
      ))}
    </ul>
  )
}
