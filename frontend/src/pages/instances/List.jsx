import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { useTranslation } from 'react-i18next'
import { API_ROOT, api } from '../../api/client.js'
import { useNow } from '../../components/Ago.jsx'
import Card from '../../components/Card.jsx'
import Chips from '../../components/Chips.jsx'
import DataTable from '../../components/DataTable.jsx'
import EmptyState from '../../components/EmptyState.jsx'
import Icon from '../../components/Icon.jsx'
import PageHeader from '../../components/PageHeader.jsx'
import { VerdictMark } from '../../components/Verdict.jsx'
import { useScope } from '../../scope/index.js'
import { canReach } from '../../shell/access.js'
import { useSession } from '../../shell/session.jsx'
import { hostOf } from '../enroll/format.js'
import StatePill from './StatePill.jsx'
import {
  GROUPINGS, KEPT_STATES, bounded, databaseText, dataOf, durationText, familyOf, familyText, groupRows, modeText, secondsSince,
  verdictOf, versionOf,
} from './data.js'
import '../../styles/instances.css'

const REFRESH_MS = 30000
// at most this many state reads at once
const PARALLEL = 3
const GROUPING_LABEL = { env: 'instances:list.byEnv', client: 'instances:list.byClient', flat: 'instances:list.flat' }

async function eachLimited(items, fn) {
  const out = new Array(items.length)
  let next = 0
  const worker = async () => {
    while (next < items.length) {
      const i = next
      next += 1
      out[i] = await fn(items[i])
    }
  }
  await Promise.all(Array.from({ length: Math.min(PARALLEL, items.length) }, worker))
  return out
}

/** The instances of the scope, each with its last state, and the worst posture verdict of each. */
function useFleet(scope) {
  const [fleet, setFleet] = useState({ status: 'loading' })
  const run = useRef(0)
  // no state is set before the first answer: the caller shows "loading" itself when it asks again
  const load = useCallback(async (quiet) => {
    run.current += 1
    const mine = run.current
    let list
    try {
      list = await api.get('/instances')
    } catch (error) {
      if (mine === run.current && (!quiet || error?.status)) setFleet({ status: 'error', httpStatus: error?.status ?? null })
      return
    }
    const instances = Array.isArray(list?.instances) ? list.instances : []
    const states = await eachLimited(instances, (x) => api.get(`/instances/${x.id}/state`, { scope: false }).catch(() => null))
    const posture = instances.length ? await api.get('/posture/overview').catch(() => null) : null
    const worst = new Map((posture?.matrix || []).map((m) => [m.instance_id, m.worst]))
    if (mine !== run.current) return
    setFleet({ status: 'ready', rows: instances.map((x, i) => ({ ...x, state: states[i], worst: worst.get(x.id) })) })
  }, [])
  useEffect(() => {
    load(false)
    const id = setInterval(() => load(true), REFRESH_MS)
    return () => clearInterval(id)
  }, [load, scope])
  const retry = () => {
    setFleet({ status: 'loading' })
    load(false)
  }
  return [fleet, retry]
}

function ReadAge({ state, now }) {
  const { t } = useTranslation()
  const at = state?.last_answer_at || state?.last_poll_at
  if (!at) return <span className="muted">–</span>
  const old = KEPT_STATES.has(state.state) || (state.state !== 'unsupported' && !state.fresh)
  return <span className={old ? 't-bad' : 'muted'}>{durationText(t, secondsSince(at, now))}</span>
}

/** The version the instance gave; one from an earlier reading, not the last poll, is marked as kept. */
function VersionCell({ x }) {
  const { t } = useTranslation()
  const version = versionOf(dataOf(x.state), x)
  if (!version) return <span className="mono" data-version>–</span>
  // kept only when an answer exists without a fresh version: never read, or no state, leaves the enrolment's version unmarked
  const kept = dataOf(x.state) != null && (x.state.fresh !== true || typeof dataOf(x.state).version !== 'string')
  return (
    <span className={kept ? 'mono muted' : 'mono'} data-version data-kept={kept ? '' : undefined} title={kept ? t('instances:list.versionKept') : undefined}>
      {bounded(version, 40)}
      {kept ? <><Icon name="clock" /><span className="sr-only">{t('instances:list.versionKept')}</span></> : null}
    </span>
  )
}

/** Instances: the inventory of the scope, grouped by environment, by client or flat. */
export default function List() {
  const { t } = useTranslation()
  const { operator } = useSession()
  const { scope, options, setScope } = useScope()
  const [params] = useSearchParams()
  const grouping = GROUPINGS.includes(params.get('group')) ? params.get('group') : 'env'
  const [fleet, reload] = useFleet(scope)
  const now = useNow(5000)
  const admin = canReach(operator?.role, 'enroll')

  const exportHref = `${API_ROOT}/instances/export.csv${scope ? `?scope=${encodeURIComponent(scope)}` : ''}`
  const actions = (
    <>
      <a className="btn" href={exportHref} download data-export>
        <Icon name="download" />
        {t('instances:list.export')}
      </a>
      {admin ? (
        <Link className="btn pri" to="/instances/add" data-add>
          <Icon name="plus" />
          {t('instances:list.add')}
        </Link>
      ) : null}
    </>
  )

  let body
  if (fleet.status === 'loading') {
    body = <EmptyState role="status">{t('instances:fleet.loading')}</EmptyState>
  } else if (fleet.status === 'error') {
    body = (
      <EmptyState
        role="alert"
        title={t('instances:fleet.loadError')}
        actions={<button type="button" className="btn" onClick={reload}>{t('instances:fleet.retry')}</button>}
      >
        {fleet.httpStatus ? t('instances:fleet.loadErrorCause', { status: fleet.httpStatus, request: `GET ${API_ROOT}/instances` }) : null}
      </EmptyState>
    )
  } else if (!fleet.rows.length) {
    // a narrowed scope with nothing in it is a filter to reset; else the scope itself is empty
    const narrowed = scope !== null && (options.wholeFleet || options.wholeScope)
    if (narrowed) {
      body = (
        <EmptyState
          title={t('instances:fleet.noMatchTitle')}
          actions={<button type="button" className="btn" onClick={() => setScope(null)}>{t('instances:fleet.reset')}</button>}
        >
          {t('instances:fleet.noMatchText')}
        </EmptyState>
      )
    } else if (admin) {
      body = (
        <EmptyState
          title={t('instances:fleet.emptyTitle')}
          actions={<Link className="btn pri" to="/instances/add"><Icon name="plus" />{t('instances:list.add')}</Link>}
        >
          {t('instances:fleet.emptyText')}
        </EmptyState>
      )
    } else {
      body = <EmptyState title={t('instances:fleet.emptyViewerTitle')}>{t('instances:fleet.emptyViewerText')}</EmptyState>
    }
  } else {
    const hideEnv = grouping === 'env'
    const columns = [
      {
        key: 'instance',
        label: t('instances:col.instance'),
        render: (x) => (
          <>
            <Link className="nm" to={`/instances/${x.id}`} data-instance={x.name}>{bounded(x.name, 120)}</Link>
            <span className="sub">{hostOf(x.url)}</span>
          </>
        ),
      },
      { key: 'state', label: t('instances:col.state'), render: (x) => <StatePill state={x.state?.state ?? 'unknown'} /> },
      { key: 'version', label: t('instances:col.version'), className: 'nw', render: (x) => <VersionCell x={x} /> },
      { key: 'mode', label: t('instances:col.mode'), className: 'nw', render: (x) => (dataOf(x.state) ? modeText(t, dataOf(x.state), x) : '–') },
      { key: 'package', label: t('instances:col.package'), render: (x) => familyText(t, familyOf(dataOf(x.state))) ?? '–' },
      { key: 'database', label: t('instances:col.database'), className: 'nw', render: (x) => databaseText(dataOf(x.state)) ?? '–' },
      {
        key: 'labels',
        label: t('instances:col.labels'),
        render: (x) => {
          const shown = (x.labels || []).filter((l) => !(hideEnv && l.startsWith('env:')))
          return shown.length ? <Chips items={shown.map((l) => ({ key: l, label: l }))} /> : <span className="muted">–</span>
        },
      },
      {
        key: 'posture',
        label: t('instances:col.posture'),
        className: 'c',
        render: (x) => (
          <span title={t('instances:list.worstTip')} data-worst={verdictOf(x.worst)}>
            <VerdictMark value={verdictOf(x.worst)} />
          </span>
        ),
      },
      { key: 'read', label: t('instances:col.read'), className: 'rg', render: (x) => <span data-read><ReadAge state={x.state} now={now} /></span> },
    ]
    body = (
      <DataTable
        columns={columns}
        rows={groupRows(t, fleet.rows, grouping)}
        caption={t('instances:list.title')}
      />
    )
  }

  const count = fleet.status === 'ready' ? fleet.rows.length : null
  const seg = (
    <span className="seg" role="group" aria-label={t('instances:list.grouping')}>
      {GROUPINGS.map((g) => (
        <Link key={g} to={g === 'env' ? '/instances' : `/instances?group=${g}`} className={g === grouping ? 'on' : ''} aria-current={g === grouping ? 'true' : undefined} data-grouping={g}>
          {t(GROUPING_LABEL[g])}
        </Link>
      ))}
    </span>
  )
  return (
    <>
      <PageHeader title={t('instances:list.title')} lead={t('instances:list.lead')} actions={actions} />
      <Card title={count == null ? t('instances:list.title') : t('instances:list.count', { count })} aside={count ? seg : null} flush data-card="instances">
        {body}
      </Card>
    </>
  )
}
