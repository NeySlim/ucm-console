import { useTranslation } from 'react-i18next'
import Card from '../../components/Card.jsx'
import { VerdictMark } from '../../components/Verdict.jsx'
import { bounded, dataOf } from './data.js'

const NAMES = {
  database: 'instances:checks.database',
  scheduler: 'instances:checks.scheduler',
  disk: 'instances:checks.disk',
  filesystem: 'instances:checks.disk',
  keys: 'instances:checks.keys',
  key_storage: 'instances:checks.keys',
  cluster: 'instances:checks.cluster',
}
const TONE = { ok: 'ok', warning: 'warn', degraded: 'warn', maintenance: 'warn' }

/**
 * The readiness checks as the instance reports them. Names and messages come from the instance: shown as text,
 * bounded, never as markup.
 */
export default function Checks({ state }) {
  const { t } = useTranslation()
  const data = dataOf(state)
  // an answer that is not fresh says nothing of today's checks: "Not read", as the posture, never a stale OK
  const checks = state?.fresh && data?.health?.checks && typeof data.health.checks === 'object' ? Object.entries(data.health.checks) : []
  return (
    <Card title={t('instances:checks.title')} foot={t('instances:checks.lead')} flush data-card="checks">
      {checks.length ? (
        <ul className="dims checks-list">
          {checks.map(([name, check]) => {
            const status = typeof check?.status === 'string' ? check.status : ''
            const tone = TONE[status] || 'bad'
            const message = typeof check?.message === 'string' ? check.message : ''
            return (
              <li key={name} data-check={bounded(name, 64)}>
                <VerdictMark value={tone} />
                <b>{NAMES[name] ? t(NAMES[name]) : bounded(name, 64)}</b>
                <span className={tone === 'ok' ? 'muted' : ''}>
                  {tone === 'ok' ? t('instances:checks.ok') : [bounded(status, 40), bounded(message)].filter(Boolean).join(': ')}
                </span>
              </li>
            )
          })}
        </ul>
      ) : (
        <div className="body muted">{t('instances:notRead')}</div>
      )}
    </Card>
  )
}
