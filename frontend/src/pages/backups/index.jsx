import { Link } from 'react-router'
import { useTranslation } from 'react-i18next'
import Ago, { useNow } from '../../components/Ago.jsx'
import Card from '../../components/Card.jsx'
import DataTable from '../../components/DataTable.jsx'
import EmptyState from '../../components/EmptyState.jsx'
import PageHeader from '../../components/PageHeader.jsx'
import Tile from '../../components/Tile.jsx'
import Verdict from '../../components/Verdict.jsx'
import { toneOf, useScopedGet } from '../expiry/shared.js'
import { hoursText } from './hours.js'
import { hostOf } from '../enroll/format.js'
import '../../styles/views.css'

// the verdict's word in this table: a failed run and a missing schedule are both an action
function verdictText(t, row) {
  if (row.verdict === 'ok') return t('posture:backups.within')
  if (row.verdict === 'watch') return t('posture:backups.late')
  if (row.verdict === 'action') return t(row.code === 'backup_not_scheduled' ? 'posture:backups.unscheduled' : 'posture:backups.failed')
  return t('posture:backups.unread')
}

/** Hours since the newest archive: the server's when it judged the age, else from the archive's date. */
function ageHours(row, now) {
  if (Number.isFinite(row.params?.age_hours)) return row.params.age_hours
  const at = row.last_archive_at ? Date.parse(row.last_archive_at) : NaN
  return Number.isNaN(at) ? null : Math.max(0, (now - at) / 3600000)
}

/** The age against twice the objective, the objective's mark at the middle: the bar never shows an age alone. */
function AgeBar({ row, now }) {
  const { t } = useTranslation()
  if (row.verdict === 'unread') return null
  const objective = row.objective.backup_max_age_hours
  const age = ageHours(row, now)
  const ratio = age === null ? 0 : Math.min(age / (objective * 2), 1)
  const label = `${t('posture:backups.colAge')}: ${age === null ? '–' : hoursText(t, Math.floor(age))} / ${hoursText(t, objective)}`
  return (
    <div className="bar age" role="img" aria-label={label} title={label} data-ratio={ratio.toFixed(3)}>
      <i className={toneOf(row.verdict)} style={{ width: `${ratio * 100}%` }} />
      <u className="mark" data-objective={objective} />
    </div>
  )
}

function lastRun(t, outcome) {
  if (outcome === 'failed') return <span className="t-bad">{t('posture:backups.runFailed')}</span>
  if (outcome === 'ok') return t('posture:backups.runOk')
  return '–'
}

/** Backups: each instance of the scope against the objective of its labels, the unread ones included. */
export default function Backups() {
  const { t } = useTranslation()
  const [state, reload] = useScopedGet('/posture/backups')
  const [objectives] = useScopedGet('/objectives')
  const data = state.status === 'ready' ? state.data : null
  const rows = Array.isArray(data?.backups) ? data.backups : []
  const byVerdict = data?.by_verdict ?? {}
  const byCode = data?.by_code ?? {}
  const read = (byVerdict.ok ?? 0) + (byVerdict.watch ?? 0) + (byVerdict.action ?? 0)
  const failed = byCode.backup_failed ?? 0
  const unscheduled = byCode.backup_not_scheduled ?? 0
  // with unread instances and no finding, "none" and "in order" are not known: the tiles say "Not read"
  const unknown = (byVerdict.unread ?? 0) > 0 && (byVerdict.watch ?? 0) === 0 && (byVerdict.action ?? 0) === 0
  const notRead = t('posture:phrase.notRead')
  const table = objectives.status === 'ready' ? objectives.data : null
  const set = table?.objectives?.length
    ? t('posture:backups.tileWithinSub', { objectives: table.objectives.map((o) => `${o.label} ${hoursText(t, o.backup_max_age_hours)}`).join(', '), default: hoursText(t, table.default_hours) })
    : table
      ? t('posture:backups.tileWithinEvery', { default: hoursText(t, table.default_hours) })
      : null
  const now = useNow(60000)

  const columns = [
    {
      key: 'instance',
      label: t('posture:backups.colInstance'),
      render: (r) => (
        <>
          <Link className="nm" to={`/instances/${r.instance_id}`}>
            {r.name}
          </Link>
          <span className="sub">{hostOf(r.url)}</span>
        </>
      ),
    },
    { key: 'verdict', label: t('posture:backups.colVerdict'), render: (r) => <Verdict value={toneOf(r.verdict)}>{verdictText(t, r)}</Verdict> },
    {
      key: 'newest',
      label: t('posture:backups.colNewest'),
      render: (r) => (r.verdict !== 'unread' && r.last_archive_at ? <Ago at={r.last_archive_at} precision="hours" /> : '–'),
    },
    { key: 'age', label: t('posture:backups.colAge'), render: (r) => <AgeBar row={r} now={now} /> },
    {
      key: 'objective',
      label: t('posture:backups.colObjective'),
      className: 'rg',
      render: (r) => <span title={r.objective.label ?? undefined}>{hoursText(t, r.objective.backup_max_age_hours)}</span>,
    },
    { key: 'last', label: t('posture:backups.colLastRun'), render: (r) => (r.verdict === 'unread' ? '–' : lastRun(t, r.last_outcome)) },
  ]

  return (
    <>
      <PageHeader title={t('posture:backups.title')} lead={t('posture:backups.lead')} />
      {state.status === 'loading' ? <EmptyState>{t('common:loading')}</EmptyState> : null}
      {state.status === 'error' ? (
        <EmptyState role="alert" actions={<button type="button" className="btn" onClick={reload}>{t('posture:views.retry')}</button>}>
          {t('common:loadError')}
        </EmptyState>
      ) : null}
      {data ? (
        <>
          <div className="tiles">
            <Tile
              label={t('posture:backups.tileWithin')}
              value={
                <>
                  {byVerdict.ok ?? 0} <small>/ {read}</small>
                </>
              }
              sub={read === 0 && unknown ? notRead : set}
              verdict={unknown ? 'na' : (byVerdict.ok ?? 0) === read ? 'ok' : 'warn'}
            />
            <Tile
              label={t('posture:backups.tileFailed')}
              value={failed}
              sub={failed ? t('posture:backups.tileFailedSub') : unknown ? notRead : t('posture:backups.tileFailedNone')}
              verdict={failed ? 'bad' : unknown ? 'na' : 'ok'}
            />
            <Tile
              label={t('posture:backups.tileUnscheduled')}
              value={unscheduled}
              sub={unscheduled ? t('posture:backups.tileUnscheduledSub') : unknown ? notRead : t('posture:backups.tileUnscheduledNone')}
              verdict={unscheduled ? 'bad' : unknown ? 'na' : 'ok'}
            />
            <Tile label={t('posture:backups.tileUnread')} value={byVerdict.unread ?? 0} sub={t('posture:backups.tileUnreadSub')} to="/instances" />
          </div>
          <Card title={t('posture:backups.table')} aside={t('posture:backups.covers')} foot={t('posture:backups.foot')} flush>
            <DataTable
              columns={columns}
              rows={rows}
              rowKey={(r) => r.instance_id}
              caption={t('posture:backups.table')}
              empty={<EmptyState>{t('posture:views.noInstance')}</EmptyState>}
            />
          </Card>
        </>
      ) : null}
    </>
  )
}
