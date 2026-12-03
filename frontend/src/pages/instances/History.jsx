import { useTranslation } from 'react-i18next'
import Ago from '../../components/Ago.jsx'
import Card from '../../components/Card.jsx'
import DataTable from '../../components/DataTable.jsx'
import StatePill from './StatePill.jsx'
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

/** The state transitions the collector recorded on the retention window, newest first. */
export default function History({ history, now }) {
  const { t } = useTranslation()
  const rows = Array.isArray(history?.transitions) ? history.transitions : []
  const columns = [
    { key: 'at', label: t('instances:history.colWhen'), className: 'nw', render: (r) => <Ago at={r.at} now={now} /> },
    { key: 'from', label: t('instances:history.colFrom'), render: (r) => (r.from ? <StatePill state={r.from} /> : '–') },
    { key: 'to', label: t('instances:history.colTo'), render: (r) => <StatePill state={r.to} /> },
    { key: 'cause', label: t('instances:history.colCause'), render: (r) => <Cause code={r.cause} to={r.to} /> },
  ]
  return (
    <Card title={t('instances:history.title')} flush data-card="history">
      <DataTable
        className="inst-history"
        columns={columns}
        rows={rows}
        rowKey={(r, i) => `${r.at}:${i}`}
        caption={t('instances:history.title')}
        empty={<div className="body muted">{t('instances:history.empty')}</div>}
      />
    </Card>
  )
}
