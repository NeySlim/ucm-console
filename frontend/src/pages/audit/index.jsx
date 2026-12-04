import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { useTranslation } from 'react-i18next'
import { API_ROOT, api } from '../../api/client.js'
import Card from '../../components/Card.jsx'
import DataTable from '../../components/DataTable.jsx'
import Dialog from '../../components/Dialog.jsx'
import EmptyState from '../../components/EmptyState.jsx'
import Icon from '../../components/Icon.jsx'
import PageHeader from '../../components/PageHeader.jsx'
import { formatWhen } from '../admin/parts/format.js'
import { ACTIONS, actionLabel } from './actions.js'
import '../../styles/auth.css'
import '../../styles/admin.css'

const PER_PAGE = 50
const quiet = { scope: false }
// tinted pills, as the mockup's
const OUTCOMES = {
  ok: ['s-ok', 'check', 'audit:audit.ok'],
  failed: ['s-warn', 'alert', 'audit:audit.failed'],
  refused: ['s-bad', 'x', 'audit:audit.refused'],
}

function Outcome({ result }) {
  const { t } = useTranslation()
  const [tone, icon, key] = OUTCOMES[result] || ['s-na', 'minus', null]
  return (
    <span className={`pill ${tone}`}>
      <Icon name={icon} />
      {key ? t(key) : result}
    </span>
  )
}

/** What an entry is about: its instance, else the label or the operator its details name. */
function targetOf(entry, names) {
  if (entry.instance_name || entry.instance_id) return entry.instance_name || `#${entry.instance_id}`
  const d = entry.details && typeof entry.details === 'object' && !Array.isArray(entry.details) ? entry.details : {}
  if (typeof d.label === 'string') return d.label
  if (typeof d.before === 'string' && typeof d.after === 'string') return `${d.before} → ${d.after}`
  if (typeof d.username === 'string') return d.username
  if (d.operator_id !== undefined && d.operator_id !== null) return names.get(String(d.operator_id)) ?? `#${d.operator_id}`
  return ''
}

// actors that are not operators: the console itself (collector, alerts) and its command line
const ACTORS = { system: 'audit:audit.actorSystem', cli: 'audit:audit.actorCli' }

/** The target as a chip, as the mockup's; an instance's leads to its page while the instance exists. */
function Target({ entry, names, existing }) {
  const text = targetOf(entry, names)
  if (!text) return null
  if (entry.instance_id && existing?.has(String(entry.instance_id))) {
    return (
      <Link className="chip" to={`/instances/${entry.instance_id}`}>
        <b>{text}</b>
      </Link>
    )
  }
  return (
    <span className="chip">
      <b>{text}</b>
    </span>
  )
}

/** Audit log: read only. Filters, the chain's verification, the export, and one entry's detail as text. */
export default function Audit() {
  const { t, i18n } = useTranslation()
  const [search, setSearch] = useState('')
  const [filters, setFilters] = useState({ q: '', action: '', result: '', page: 1 })
  const [list, setList] = useState({ status: 'loading', entries: [], total: 0 })
  const [names, setNames] = useState(new Map())
  // the instances that still exist; until they are read, no target is a link
  const [existing, setExisting] = useState(null)
  const [verdict, setVerdict] = useState(null)
  const [detail, setDetail] = useState(null)
  const [round, setRound] = useState(0)

  // the search box waits for a pause in typing before it asks the server
  useEffect(() => {
    const timer = setTimeout(() => setFilters((f) => (f.q === search.trim() ? f : { ...f, q: search.trim(), page: 1 })), 250)
    return () => clearTimeout(timer)
  }, [search])

  useEffect(() => {
    let live = true
    const query = { per_page: PER_PAGE, page: filters.page, q: filters.q || undefined, action: filters.action || undefined, result: filters.result || undefined }
    api.get('/audit', { ...quiet, query }).then(
      (data) => live && setList({ status: 'ready', entries: data?.entries || [], total: data?.total || 0 }),
      () => live && setList({ status: 'error', entries: [], total: 0 }),
    )
    return () => {
      live = false
    }
  }, [filters, round])

  useEffect(() => {
    let live = true
    api.get('/operators', quiet).then(
      (ops) => live && setNames(new Map((Array.isArray(ops) ? ops : []).map((o) => [String(o.id), o.username]))),
      () => {},
    )
    api.get('/instances', quiet).then(
      (found) => live && setExisting(new Set((Array.isArray(found?.instances) ? found.instances : []).map((i) => String(i.id)))),
      () => {},
    )
    return () => {
      live = false
    }
  }, [])

  const operatorOf = (e) => names.get(String(e.actor)) ?? (e.action === 'unknown_account' ? t('audit:audit.unknownAccount') : ACTORS[e.actor] ? t(ACTORS[e.actor]) : e.actor ?? '')
  const actionOf = (e) => actionLabel(t, e.action, e.details) ?? <span className="mono">{e.action}</span>
  const choose = (field) => (e) => setFilters((f) => ({ ...f, [field]: e.target.value, page: 1 }))

  const verify = () => {
    setVerdict({ status: 'running', total: null })
    // the whole log's size, whatever the filter: the verification reads every entry
    api.get('/audit', { ...quiet, query: { per_page: 1 } }).then(
      (data) => setVerdict((v) => (v?.status === 'running' && Number.isInteger(data?.total) ? { ...v, total: data.total } : v)),
      () => {},
    )
    api.post('/audit/verify', undefined, quiet).then(
      (v) => {
        setVerdict(v?.valid ? { status: 'ok', count: v.count } : { status: 'broken', rank: v?.first_bad_rank })
        setRound((r) => r + 1)
      },
      () => setVerdict({ status: 'error' }),
    )
  }
  const open = (rank) =>
    api.get(`/audit/${rank}`, quiet).then(
      (entry) => setDetail(entry),
      () => {},
    )

  const columns = [
    { key: 'at', label: t('audit:audit.colWhen'), className: 'nw', render: (e) => formatWhen(e.at, i18n.resolvedLanguage) },
    { key: 'actor', label: t('audit:audit.colOperator'), render: operatorOf },
    {
      key: 'action',
      label: t('audit:audit.colAction'),
      render: (e) => (
        <button type="button" className="linkish" onClick={() => setDetail(e)}>
          {actionOf(e)}
        </button>
      ),
    },
    { key: 'target', label: t('audit:audit.colTarget'), render: (e) => <Target entry={e} names={names} existing={existing} /> },
    { key: 'result', label: t('audit:audit.colOutcome'), render: (e) => <Outcome result={e.result} /> },
    { key: 'address', label: t('audit:audit.colAddress'), render: (e) => <span className="mono">{e.address || ''}</span> },
  ]

  // the CSV export keeps the filter of the page; the JSON export is the whole chain
  const csvQuery = new URLSearchParams(Object.entries({ q: filters.q, action: filters.action, result: filters.result }).filter(([, v]) => v)).toString()
  const from = list.total ? (filters.page - 1) * PER_PAGE + 1 : 0
  const to = Math.min(filters.page * PER_PAGE, list.total)

  return (
    <>
      <PageHeader
        title={t('audit:audit.title')}
        lead={t('audit:audit.lead')}
        actions={
          <>
            <button type="button" className="btn" disabled={verdict?.status === 'running'} onClick={verify}>
              <Icon name="check" />
              {t('audit:audit.verify')}
            </button>
            <a className="btn" href={`${API_ROOT}/audit/export.csv${csvQuery ? `?${csvQuery}` : ''}`} download>
              <Icon name="download" />
              {t('audit:audit.export')}
            </a>
            <a className="btn" href={`${API_ROOT}/audit/export.json`} download>
              {t('audit:audit.exportJson')}
            </a>
          </>
        }
      />
      {verdict?.status === 'running' ? (
        <p className="note" role="status">
          <Icon name="refresh" />
          <span>{verdict.total === null ? t('audit:audit.verifying') : t('audit:audit.verifyingCount', { count: verdict.total })}</span>
        </p>
      ) : null}
      {verdict?.status === 'ok' ? (
        <p className="note" role="status">
          <span className="t-ok"><Icon name="check" /></span>
          <span>{t('audit:audit.chainOk', { count: verdict.count })}</span>
        </p>
      ) : null}
      {verdict?.status === 'broken' ? (
        <div className="note bad" role="alert">
          <span className="t-bad"><Icon name="alert" /></span>
          <button type="button" className="linkish" onClick={() => open(verdict.rank)}>
            {t('audit:audit.chainBroken', { id: verdict.rank })}
          </button>
        </div>
      ) : null}
      {verdict?.status === 'error' ? (
        <p className="note bad" role="alert">
          <span className="t-bad"><Icon name="alert" /></span>
          <span>{t('common:loadError')}</span>
        </p>
      ) : null}
      <Card
        title={t('audit:audit.latest')}
        aside={list.status === 'ready' ? t('audit:audit.total', { count: list.total }) : null}
        foot={verdict?.status === 'ok' ? t('audit:audit.chainFoot') : null}
        flush
      >
        <div className="admin-filters">
          <input type="search" className="ui-control" aria-label={t('audit:audit.search')} placeholder={t('audit:audit.search')} value={search} onChange={(e) => setSearch(e.target.value)} />
          <select className="ui-control is-filter" aria-label={t('audit:audit.colAction')} value={filters.action} onChange={choose('action')}>
            <option value="">{t('audit:audit.allActions')}</option>
            {ACTIONS.map((a) => (
              <option key={a} value={a}>{actionLabel(t, a, null) ?? a}</option>
            ))}
          </select>
          <select className="ui-control is-filter" aria-label={t('audit:audit.colOutcome')} value={filters.result} onChange={choose('result')}>
            <option value="">{t('audit:audit.allResults')}</option>
            {Object.entries(OUTCOMES).map(([r, [, , key]]) => (
              <option key={r} value={r}>{t(key)}</option>
            ))}
          </select>
        </div>
        {list.status === 'loading' ? <EmptyState>{t('common:loading')}</EmptyState> : null}
        {list.status === 'error' ? <EmptyState role="alert">{t('common:loadError')}</EmptyState> : null}
        {list.status === 'ready' ? (
          <DataTable columns={columns} rows={list.entries} rowKey={(e) => e.rank} caption={t('audit:audit.latest')} empty={<EmptyState title={t('audit:audit.empty')} />} />
        ) : null}
        {list.status === 'ready' && list.total > PER_PAGE ? (
          <div className="pager">
            <span className="muted">{t('audit:audit.range', { from, to, total: list.total })}</span>
            <button type="button" className="btn sm" disabled={filters.page <= 1} onClick={() => setFilters((f) => ({ ...f, page: f.page - 1 }))}>
              <Icon name="left" />
              {t('audit:audit.prev')}
            </button>
            <button type="button" className="btn sm" disabled={to >= list.total} onClick={() => setFilters((f) => ({ ...f, page: f.page + 1 }))}>
              {t('audit:audit.next')}
              <Icon name="right" />
            </button>
          </div>
        ) : null}
      </Card>
      <Dialog open={detail !== null} title={detail ? `#${detail.rank} ${actionLabel(t, detail.action, detail.details) ?? detail.action}` : ''} onClose={() => setDetail(null)}>
        {detail ? (
          <dl className="kv audit-detail">
            <dt>{t('audit:audit.colWhen')}</dt>
            <dd className="mono">{detail.at}</dd>
            <dt>{t('audit:audit.colOperator')}</dt>
            <dd>{operatorOf(detail)}</dd>
            <dt>{t('audit:audit.colAction')}</dt>
            <dd className="mono">{detail.action}</dd>
            <dt>{t('audit:audit.colTarget')}</dt>
            <dd>{targetOf(detail, names)}</dd>
            <dt>{t('audit:audit.colOutcome')}</dt>
            <dd><Outcome result={detail.result} /></dd>
            <dt>{t('audit:audit.colAddress')}</dt>
            <dd className="mono">{detail.address || ''}</dd>
            <dt>{t('audit:audit.detailAgent')}</dt>
            <dd>{detail.user_agent || ''}</dd>
            <dt>{t('audit:audit.detailChain')}</dt>
            <dd className="mono hash">{detail.hash}</dd>
            <dt>{t('audit:audit.detailPrev')}</dt>
            <dd className="mono hash">{detail.prev_hash}</dd>
            <dt>{t('audit:audit.detailDetails')}</dt>
            <dd>
              <pre className="mono details">{detail.details === null || detail.details === undefined ? '' : typeof detail.details === 'string' ? detail.details : JSON.stringify(detail.details, null, 2)}</pre>
            </dd>
          </dl>
        ) : null}
      </Dialog>
    </>
  )
}
