import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import Card from '../../components/Card.jsx'
import { useNow } from '../../components/Ago.jsx'
import EmptyState from '../../components/EmptyState.jsx'
import Icon from '../../components/Icon.jsx'
import PageHeader from '../../components/PageHeader.jsx'
import { useScope } from '../../scope/index.js'
import { canReach } from '../../shell/access.js'
import { useCollector } from '../../shell/collector.jsx'
import { useSession } from '../../shell/session.jsx'
import { AddEntry } from '../enroll/Actions.jsx'
import Horizon from './Horizon.jsx'
import Matrix, { Legend } from './Matrix.jsx'
import Queue from './Queue.jsx'
import Tiles from './Tiles.jsx'
import VersionsCard from './VersionsCard.jsx'
import '../../styles/overview.css'

export const REFRESH_MS = 60000

function hostsOf(listed) {
  const out = {}
  for (const x of Array.isArray(listed?.instances) ? listed.instances : []) {
    try {
      out[x.id] = new URL(x.url).host
    } catch {
      // an address that does not parse is left out
    }
  }
  return out
}
const OVERVIEW = '/posture/overview'

/**
 * The overview and the expiries of the chosen scope, read again when the scope changes and every REFRESH_MS.
 * An answer belongs to the scope it was asked for: one of another scope is never shown.
 */
function usePosture(scope) {
  const [answer, setAnswer] = useState({ scope: undefined })
  const [round, setRound] = useState(0)
  const reload = useCallback(() => setRound((n) => n + 1), [])
  useEffect(() => {
    let live = true
    // the inventory only adds each instance's address under its name in the matrix
    const inventory = api.get('/instances').catch(() => null)
    Promise.all([api.get(OVERVIEW), api.get('/posture/expiry', { query: { horizon: 365 } }), inventory]).then(
      ([overview, expiry, listed]) =>
        live && setAnswer({ scope, status: 'ready', overview, expiries: expiry?.expiries ?? [], hosts: hostsOf(listed) }),
      (error) => live && setAnswer({ scope, status: 'error', error }),
    )
    const id = setInterval(() => setRound((n) => n + 1), REFRESH_MS)
    return () => {
      live = false
      clearInterval(id)
    }
  }, [scope, round])
  return [answer.scope === scope ? answer : { status: 'loading' }, reload]
}

function Failure({ error, onRetry }) {
  const { t } = useTranslation()
  return (
    <EmptyState
      role="alert"
      title={t('overview:loadError')}
      actions={<button type="button" className="btn" onClick={onRetry}><Icon name="refresh" />{t('overview:retry')}</button>}
    >
      {error?.status ? t('overview:loadErrorCause', { status: error.status, request: `GET /api/v1${OVERVIEW}` }) : null}
    </EmptyState>
  )
}

function EmptyFleet() {
  const { t } = useTranslation()
  const { operator } = useSession()
  return canReach(operator?.role, 'enroll') ? (
    <EmptyState title={t('overview:emptyTitle')} actions={<AddEntry />}>{t('overview:emptyText')}</EmptyState>
  ) : (
    <EmptyState title={t('overview:emptyViewerTitle')}>{t('overview:emptyViewerText')}</EmptyState>
  )
}

/** Fleet posture: what needs a decision in the chosen scope, before the detail of any one instance. */
export default function Overview() {
  const { t } = useTranslation()
  const { scope } = useScope()
  const collector = useCollector()
  const [state, reload] = usePosture(scope)
  const now = useNow(60000)
  const data = state.overview

  let body
  if (state.status === 'loading') body = <EmptyState>{t('overview:loading')}</EmptyState>
  else if (state.status === 'error') body = <Failure error={state.error} onRetry={reload} />
  else if (!data?.tiles?.instances) body = <EmptyFleet />
  else {
    body = (
      <>
        <Tiles tiles={data.tiles} answering={collector?.instances} current={data.versions?.current} />
        <div className="grid g2">
          <Queue lines={data.queue} unread={Object.values(data.tiles?.by_dimension ?? {}).some((d) => d?.unread > 0)} now={now} onChanged={reload} />
          <div className="stack-v">
            <Card
              title={t('overview:horizon.title')}
              aside={<Link className="more" to="/expiry">{t('overview:horizon.all')}<Icon name="right" /></Link>}
            >
              <Horizon expiries={state.expiries} compact now={now} />
            </Card>
            <Card
              title={t('overview:versions.title')}
              aside={<Link className="more" to="/versions">{t('overview:versions.drift')}<Icon name="right" /></Link>}
            >
              <VersionsCard versions={data.versions} />
            </Card>
          </div>
        </div>
        <Card
          className="card ov-matrix"
          title={t('overview:matrix.title')}
          aside={t('overview:matrix.hint')}
          foot={<Legend />}
          flush
        >
          <Matrix dimensions={data.dimensions} rows={data.matrix} hosts={state.hosts} now={now} />
        </Card>
      </>
    )
  }

  return (
    <>
      <PageHeader
        title={t('overview:title')}
        lead={t('overview:lead')}
        actions={
          <>
            <Link className="btn" to="/reports?kind=fleet_posture"><Icon name="file" />{t('overview:report')}</Link>
            <AddEntry />
          </>
        }
      />
      {body}
    </>
  )
}
