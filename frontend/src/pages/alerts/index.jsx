import { useCallback, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import Ago, { useNow } from '../../components/Ago.jsx'
import Card from '../../components/Card.jsx'
import DataTable from '../../components/DataTable.jsx'
import EmptyState from '../../components/EmptyState.jsx'
import PageHeader from '../../components/PageHeader.jsx'
import { VERDICT_LABEL, VerdictMark } from '../../components/Verdict.jsx'
import { useScope } from '../../scope/index.js'
import { REFRESH_MS } from '../../shell/collector.jsx'
import { refreshAlertsCount } from '../../shell/alertsCount.js'
import { useSession } from '../../shell/session.jsx'
import { alertTitle, glyphOf, lineOf, shortened } from './title.js'
import './alerts.css'

export const DAYS = 30
const STATE = { open: 'alerts:state.open', acknowledged: 'alerts:state.acknowledged', closed: 'alerts:state.closed' }
// the server lets a fleet operator acknowledge, and a console administrator above it
const ACKNOWLEDGES = new Set(['fleet_operator', 'console_admin'])
const list = (v) => (Array.isArray(v) ? v : [])
const UNREAD = Symbol('queue not read')

/**
 * The alerts of the chosen scope (`open`: the live ones, acknowledged included; `all`: plus those closed in the
 * last DAYS days) and the queue "To handle" that titles them, read again every REFRESH_MS. An answer is kept
 * with the request it answers; a failed reread keeps what is shown.
 */
function useAlerts(view) {
  const { scope } = useScope()
  const key = JSON.stringify([view, scope])
  const [held, setHeld] = useState({ key: null, status: 'loading' })
  const [round, setRound] = useState(0)
  const reload = useCallback(() => setRound((n) => n + 1), [])
  useEffect(() => {
    let live = true
    const query = view === 'all' ? { state: 'all', days: DAYS } : { state: 'open' }
    Promise.all([api.get('/alerts', { query }), api.get('/posture/overview').catch(() => UNREAD)]).then(
      ([listed, overview]) => {
        if (!live) return
        setHeld({ key, status: 'ready', alerts: list(listed?.alerts), queue: list(overview?.queue), queueRead: overview !== UNREAD })
        refreshAlertsCount()
      },
      () => live && setHeld((h) => (h.key === key && h.status === 'ready' ? h : { key, status: 'error' })),
    )
    const id = setInterval(() => setRound((n) => n + 1), REFRESH_MS)
    return () => {
      live = false
      clearInterval(id)
    }
  }, [key, view, round])
  const replace = useCallback((alert) => setHeld((h) => (h.alerts ? { ...h, alerts: h.alerts.map((a) => (a.id === alert.id ? alert : a)) } : h)), [])
  return [held.key === key ? held : { key, status: 'loading' }, reload, replace]
}

function Filters({ view, live }) {
  const { t } = useTranslation()
  const items = [
    ['open', '', live == null ? t('alerts:filter.open') : t('alerts:filter.openCount', { count: live })],
    ['all', '?state=all', t('alerts:filter.all')],
  ]
  return (
    <span className="seg" role="group" aria-label={t('alerts:filters')}>
      {items.map(([name, search, label]) => (
        <Link key={name} to={{ search }} className={name === view ? 'on' : ''} aria-current={name === view ? 'true' : undefined}>
          {label}
        </Link>
      ))}
    </span>
  )
}

// action required, then needs attention, then closed (in order now); the server's date order within each
const RANK = { action: 0, watch: 1 }
const rankOf = (a) => (a.state === 'closed' ? 2 : RANK[a.severity] ?? 1)
const byVerdict = (alerts) => [...alerts].sort((a, b) => rankOf(a) - rankOf(b))

/** Alerts: one per cause, open, acknowledged by an operator, or closed by itself; nothing is sent at present. */
export default function Alerts() {
  const { t } = useTranslation()
  const { operator } = useSession()
  const [params] = useSearchParams()
  const view = params.get('state') === 'all' ? 'all' : 'open'
  const [state, reload, replace] = useAlerts(view)
  const [busy, setBusy] = useState(null)
  const [notice, setNotice] = useState(null)
  const now = useNow(60000)
  const mayAcknowledge = ACKNOWLEDGES.has(operator?.role)
  const alerts = state.status === 'ready' ? byVerdict(state.alerts) : []
  const live = state.status === 'ready' ? alerts.filter((a) => a.state !== 'closed').length : null
  // the queue "To handle" holds the parameters of the titles: without it some live alerts are titled generically
  const short = state.status === 'ready' && !state.queueRead && alerts.some((a) => a.state !== 'closed' && shortened(a, null))

  const acknowledge = async (alert) => {
    setBusy(alert.id)
    setNotice(null)
    try {
      replace(await api.post(`/alerts/${alert.id}/acknowledge`, undefined, { scope: false }))
    } catch (error) {
      setNotice(error?.code === 'alert_closed' ? 'alerts:ackClosed' : 'alerts:ackFailed')
    } finally {
      setBusy(null)
      reload()
    }
  }

  const columns = [
    {
      key: 'alert',
      label: t('alerts:col.alert'),
      render: (a) => {
        const title = alertTitle(t, a, lineOf(a, state.queue ?? []), now)
        // a closed alert: the mockup's check, named by its state; a live one: the glyph of its severity
        const closed = a.state === 'closed'
        const glyph = closed ? 'ok' : glyphOf(a.severity)
        return (
          <span className="alert-title" data-alert={a.id} data-severity={a.severity}>
            <VerdictMark value={glyph} label={closed ? t(STATE.closed) : t(VERDICT_LABEL[glyph])} />
            <b>{closed ? t('alerts:closedTitle', { title }) : title}</b>
          </span>
        )
      },
    },
    {
      key: 'instance',
      label: t('alerts:col.instance'),
      render: (a) => (
        <Link className="chip" to={`/instances/${a.instance_id}`}>
          <b>{a.name}</b>
        </Link>
      ),
    },
    // since the alert opened; a closed one, since it closed
    { key: 'since', label: t('alerts:col.since'), className: 'nw', render: (a) => <Ago at={a.state === 'closed' ? a.closed_at : a.opened_at} /> },
    { key: 'state', label: t('alerts:col.state'), render: (a) => <span data-state={a.state}>{STATE[a.state] ? t(STATE[a.state]) : '–'}</span> },
    { key: 'by', label: t('alerts:col.by'), render: (a) => (a.state !== 'open' && a.acknowledged_by_name ? a.acknowledged_by_name : <span className="muted">–</span>) },
    {
      key: 'action',
      label: <span className="sr-only">{t('alerts:col.action')}</span>,
      cardLabel: t('alerts:col.action'),
      className: 'rg',
      render: (a) =>
        mayAcknowledge && a.state === 'open' ? (
          <button type="button" className="btn sm" disabled={busy === a.id} onClick={() => acknowledge(a)}>
            {t('alerts:acknowledge')}
          </button>
        ) : null,
    },
  ]

  return (
    <>
      <PageHeader title={t('alerts:title')} lead={t('alerts:lead')} actions={<Filters view={view} live={live} />} />
      {notice ? (
        <div className="note bad alerts-notice" role="status">
          {t(notice)}
        </div>
      ) : null}
      {short ? (
        <div className="note alerts-notice" role="status">
          {t('alerts:shortened')}
        </div>
      ) : null}
      <Card title={t('alerts:card')} foot={t('alerts:foot')} flush data-card="alerts">
        {state.status === 'loading' ? <EmptyState>{t('common:loading')}</EmptyState> : null}
        {state.status === 'error' ? (
          <EmptyState role="alert" title={t('alerts:loadError')} actions={<button type="button" className="btn" onClick={reload}>{t('alerts:retry')}</button>}>
            {t('common:loadError')}
          </EmptyState>
        ) : null}
        {state.status === 'ready' ? (
          <DataTable
            columns={columns}
            rows={alerts}
            rowKey={(a) => a.id}
            caption={t('alerts:card')}
            empty={
              view === 'all' ? (
                <EmptyState title={t('alerts:emptyAll')} />
              ) : (
                <EmptyState title={t('alerts:emptyOpen')}>{t('alerts:emptyOpenText')}</EmptyState>
              )
            }
          />
        ) : null}
      </Card>
    </>
  )
}
