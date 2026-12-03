import { useTranslation } from 'react-i18next'
import { inDaysText } from '../../components/Ago.jsx'
import Card from '../../components/Card.jsx'
import { VerdictMark } from '../../components/Verdict.jsx'
import { Fingerprint } from '../enroll/parts.jsx'
import { formatFingerprint } from '../enroll/format.js'
import { bounded } from './data.js'
import { CopyButton } from './parts.jsx'

const ABSENT = '–'
const KEY_WATCH_DAYS = 14
const TRUST = { pin: 'instances:link.trustPinned', ca: 'instances:link.trustCa', system: 'instances:link.trustSystem' }

function Warning({ children }) {
  return (
    <span className="warnline" data-warning>
      <VerdictMark value="warn" />
      <span>{children}</span>
    </span>
  )
}

/**
 * How the console reaches the instance: the key's prefix (never the key), scopes, expiry and networks, the TLS
 * trust and the pinned public key in full; a key without expiry or network restriction is a warning.
 */
export default function ConsoleLink({ instance, now, onReplaceKey }) {
  const { t } = useTranslation()
  const read = instance.has_key && Array.isArray(instance.key_scopes)
  const end = instance.key_expires_at ? new Date(instance.key_expires_at).getTime() : NaN
  const days = Number.isNaN(end) ? null : (end - now) / 86400000
  const networks = Array.isArray(instance.key_networks) ? instance.key_networks.filter((n) => typeof n === 'string') : []
  const pin = instance.trust_mode === 'pin' ? instance.public_key_sha256 : null
  let expires = ABSENT
  if (days != null) expires = <span className={days < KEY_WATCH_DAYS ? 't-warn' : ''}>{inDaysText(t, Math.max(0, days))}</span>
  else if (read) expires = <Warning>{t('instances:link.keyNoExpiry')}</Warning>
  let sources = ABSENT
  if (networks.length) sources = <span className="mono">{networks.map((n) => bounded(n, 64)).join(', ')}</span>
  else if (read) sources = <Warning>{t('instances:link.keyNoNetwork')}</Warning>
  return (
    <Card
      title={t('instances:link.title')}
      aside={onReplaceKey ? <button type="button" className="btn sm" onClick={onReplaceKey}>{t('instances:link.replaceKey')}</button> : null}
      data-card="link"
    >
      <dl className="kv">
        <dt>{t('instances:link.key')}</dt>
        <dd className="mono" data-key-prefix>
          {instance.has_key && instance.key_prefix ? `${bounded(instance.key_prefix, 32)}…` : t('enroll:diag.keyMissing')}
        </dd>
        <dt>{t('instances:link.scopes')}</dt>
        <dd className="mono">{read && instance.key_scopes.length ? instance.key_scopes.map((s) => bounded(s, 64)).join(', ') : ABSENT}</dd>
        <dt>{t('instances:link.expires')}</dt>
        <dd>{expires}</dd>
        <dt>{t('instances:link.sources')}</dt>
        <dd>{sources}</dd>
        <dt>{t('instances:link.trust')}</dt>
        <dd>
          {TRUST[instance.trust_mode] ? t(TRUST[instance.trust_mode]) : ABSENT}
          {pin ? (
            <span className="mono fp copyable" data-pin>
              <span><Fingerprint hex={pin} /></span>
              <CopyButton value={formatFingerprint(pin)} what={t('instances:link.trustPinned')} />
            </span>
          ) : null}
        </dd>
        <dt>{t('instances:link.secrets')}</dt>
        <dd>{t('instances:link.secretsText')}</dd>
      </dl>
    </Card>
  )
}
