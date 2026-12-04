import { useTranslation } from 'react-i18next'
import Ago from '../../components/Ago.jsx'
import Card from '../../components/Card.jsx'
import { STATES } from '../../components/StateBadge.jsx'
import { VerdictMark } from '../../components/Verdict.jsx'
import { bounded } from './data.js'

// One phrase per typed cause of a transition (collector, instance client); keys written out for check:i18n
const CAUSE = {
  ok: 'instances:history.cause.ok',
  healthDegraded: 'instances:history.cause.healthDegraded',
  nodeLate: 'instances:history.cause.nodeLate',
  maintenance: 'instances:history.cause.maintenance',
  identityChanged: 'instances:history.cause.identityChanged',
  keyMissingScope: 'instances:history.cause.keyMissingScope',
  down: 'instances:history.cause.down',
  timeout: 'instances:history.cause.timeout',
  connect: 'instances:history.cause.connect',
  tlsUntrusted: 'instances:history.cause.tlsUntrusted',
  tlsMismatch: 'instances:history.cause.tlsMismatch',
  '401': 'instances:history.cause.401',
  '403network': 'instances:history.cause.403network',
  '403allowlist': 'instances:history.cause.403allowlist',
  '503': 'instances:history.cause.503',
  redirect: 'instances:history.cause.redirect',
  noRoute: 'instances:history.cause.noRoute',
  keyNotFound: 'instances:history.cause.keyNotFound',
  schema: 'instances:history.cause.schema',
  tooLarge: 'instances:history.cause.tooLarge',
  invalid: 'instances:history.cause.invalid',
  forbiddenAddress: 'instances:history.cause.forbiddenAddress',
}

// `invalid` into auth_failed is a 403 the instance did not type: a refusal, not a malformed answer
function Cause({ code, to }) {
  const { t } = useTranslation()
  if (!code) return '–'
  if (code === 'invalid' && to === 'auth_failed') return t('instances:history.cause.invalid403')
  const key = Object.hasOwn(CAUSE, code) ? CAUSE[code] : null
  return key ? t(key) : t('instances:history.cause.other', { code: bounded(code, 64) })
}

const stateOf = (state) => STATES[state] || ['na', 'common:verdict.na']

/** The state transitions the collector recorded on the retention window, newest first: glyph, phrase, age. */
export default function History({ history, now }) {
  const { t } = useTranslation()
  const rows = Array.isArray(history?.transitions) ? history.transitions : []
  return (
    <Card title={t('instances:history.title')} flush data-card="history">
      {rows.length ? (
        <ul className="queue inst-history">
          {rows.map((r, i) => {
            const [tone, to] = stateOf(r.to)
            return (
              <li key={`${r.at}:${i}`} data-to={r.to}>
                <VerdictMark value={tone} label={t(to)} />
                <div>
                  <div>{r.from ? t('instances:history.change', { from: t(stateOf(r.from)[1]), to: t(to) }) : t(to)}</div>
                  <div className="d"><Cause code={r.cause} to={r.to} /></div>
                </div>
                <span className="muted nw"><Ago at={r.at} now={now} /></span>
              </li>
            )
          })}
        </ul>
      ) : (
        <div className="body muted">{t('instances:history.empty')}</div>
      )}
    </Card>
  )
}
