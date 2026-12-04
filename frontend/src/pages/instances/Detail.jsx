import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import { agoText, useNow } from '../../components/Ago.jsx'
import EmptyState from '../../components/EmptyState.jsx'
import Icon from '../../components/Icon.jsx'
import PageHeader from '../../components/PageHeader.jsx'
import { useToast } from '../../components/Toast.jsx'
import { canReach } from '../../shell/access.js'
import { useSession } from '../../shell/session.jsx'
import EditInstance from '../enroll/EditInstance.jsx'
import RemoveInstance from '../enroll/RemoveInstance.jsx'
import ReplaceKey from '../enroll/ReplaceKey.jsx'
import ReviewCertificate from '../enroll/ReviewCertificate.jsx'
import ReviewIdentity from '../enroll/ReviewIdentity.jsx'
import Checks from './Checks.jsx'
import ConsoleLink from './ConsoleLink.jsx'
import History from './History.jsx'
import Identity from './Identity.jsx'
import Nodes from './Nodes.jsx'
import Posture from './Posture.jsx'
import StatePill from './StatePill.jsx'
import { KEPT_STATES, bounded, dataOf, durationText, envName, envOf, isHa, secondsSince } from './data.js'
import '../../styles/instances.css'

const REFRESH_MS = 30000
const POLL_WAIT_MS = 1000
const POLL_TRIES = 20
const POLLERS = new Set(['fleet_operator', 'console_admin'])
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

/** The four reads of one instance; a 404 of any of them is "not in your scope or no longer there". */
function useInstance(id) {
  const valid = /^\d+$/.test(String(id))
  const [view, setView] = useState({ status: 'loading' })
  const run = useRef(0)
  const load = useCallback(
    (quiet) => {
      run.current += 1
      const mine = run.current
      const get = (path) => api.get(path, { scope: false })
      return Promise.all([
        get(`/instances/${id}`), get(`/instances/${id}/state`), get(`/instances/${id}/history`), get(`/posture/instances/${id}`),
      ]).then(
        ([instance, state, history, posture]) => {
          if (mine === run.current) setView({ status: 'ready', instance, state, history, posture })
        },
        (error) => {
          if (mine !== run.current) return
          if (error?.status === 404) setView({ status: 'notFound' })
          else if (!quiet) setView({ status: 'error', httpStatus: error?.status ?? null })
        },
      )
    },
    [id],
  )
  useEffect(() => {
    if (!valid) return undefined
    load(false)
    const timer = setInterval(() => load(true), REFRESH_MS)
    return () => clearInterval(timer)
  }, [load, valid])
  const retry = () => {
    setView({ status: 'loading' })
    load(false)
  }
  // an identifier that is not a number names no instance: the same page as one outside the scope
  return [valid ? view : { status: 'notFound' }, load, retry]
}

function MoreMenu({ name, onEdit, onRemove }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const box = useRef(null)
  useEffect(() => {
    if (!open) return undefined
    const away = (e) => box.current && !box.current.contains(e.target) && setOpen(false)
    const key = (e) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('mousedown', away)
      document.removeEventListener('keydown', key)
    }
  }, [open])
  const pick = (fn) => () => {
    setOpen(false)
    fn()
  }
  return (
    <span className="more-menu" ref={box}>
      <button type="button" className="btn" aria-haspopup="menu" aria-expanded={open} aria-label={t('instances:inst.more', { name })} onClick={() => setOpen((o) => !o)}>
        <Icon name="more" />
      </button>
      {open ? (
        <div className="menu" role="menu">
          <button type="button" className="item" role="menuitem" onClick={pick(onEdit)}>{t('instances:inst.edit')}</button>
          <button type="button" className="item" role="menuitem" onClick={pick(onRemove)}>{t('instances:inst.remove')}</button>
        </div>
      ) : null}
    </span>
  )
}

/** Poll now: asks the collector for a read, then waits for it; disabled meanwhile, says why it was refused. */
function PollNow({ id, onPolled }) {
  const { t } = useTranslation()
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const live = useRef(true)
  useEffect(() => () => {
    live.current = false
  }, [])
  const poll = async () => {
    setBusy(true)
    try {
      const before = (await api.get(`/instances/${id}/state`, { scope: false }))?.last_poll_at
      await api.post(`/instances/${id}/poll`, undefined, { scope: false })
      for (let i = 0; i < POLL_TRIES && live.current; i += 1) {
        await sleep(POLL_WAIT_MS)
        const now = await api.get(`/instances/${id}/state`, { scope: false })
        if (now?.last_poll_at && now.last_poll_at !== before) break
      }
      if (live.current) await onPolled()
    } catch (error) {
      if (error?.status === 429) toast({ text: t('instances:inst.pollLimited', { seconds: error.retryAfter ?? 10 }), tone: 'warn' })
      else if (error?.code === 'suspended') toast({ text: t('instances:inst.pollSuspended'), tone: 'warn' })
      else if (error?.code === 'key_missing') toast({ text: t('enroll:diag.keyMissing'), tone: 'bad' })
      else if (error?.status !== 404) toast({ text: t('instances:inst.pollFailed'), tone: 'bad' })
      else await onPolled()
    } finally {
      if (live.current) setBusy(false)
    }
  }
  return (
    <button type="button" className="btn" onClick={poll} disabled={busy} aria-busy={busy || undefined} data-poll>
      <Icon name="refresh" />
      {busy ? t('instances:inst.polling') : t('instances:inst.pollNow')}
    </button>
  )
}

/** What the page says above the cards: a changed certificate, values kept from an older answer, nothing read. */
function Banner({ state, now, onReview }) {
  const { t } = useTranslation()
  const name = state?.state
  const age = secondsSince(state?.last_answer_at, now)
  if (name === 'tls_mismatch') {
    return (
      <div className="note bad inst-banner" role="alert" data-banner="certificate">
        <Icon name="alert" />
        <div>
          <b>{t('instances:cert.title')}</b> {t('instances:cert.text')}
          {age != null ? ` ${t('instances:cert.age', { age: durationText(t, age) })}` : ''}
          {onReview ? (
            <div className="banner-acts">
              <button type="button" className="btn sm" onClick={onReview}>{t('instances:cert.review')}</button>
            </div>
          ) : null}
        </div>
      </div>
    )
  }
  if (name === 'pending') {
    return (
      <div className="note inst-banner" role="status" data-banner="pending">
        <Icon name="clock" />
        <div>{t('instances:inst.nothingRead')}</div>
      </div>
    )
  }
  // the values below come from an older answer: their age is said, they are never shown as fresh
  if (dataOf(state) && (KEPT_STATES.has(name) || !state.fresh)) {
    return (
      <div className={`note ${KEPT_STATES.has(name) ? 'bad' : 'warn'} inst-banner`} role="status" data-banner="kept">
        <Icon name="clock" />
        <div>{t('instances:inst.keptValues', { ago: agoText(t, age) })}</div>
      </div>
    )
  }
  return null
}

/** When the collector last read the instance, and which node of a cluster answered. */
function LastPoll({ state, now }) {
  const { t } = useTranslation()
  if (!state?.last_poll_at) return null
  const ago = agoText(t, secondsSince(state.last_poll_at, now))
  const node = state.fresh && isHa(dataOf(state)) ? dataOf(state).mode.node_id : null
  return (
    <span className="last-poll" data-last-poll={state.last_poll_at}>
      {node ? t('instances:inst.lastPollBy', { ago, node: bounded(node, 64) }) : t('instances:inst.lastPoll', { ago })}
    </span>
  )
}

/** One instance: posture, identity, link with the console, nodes, checks and the last 30 days. */
export default function Detail({ id }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { operator } = useSession()
  const [view, load, retry] = useInstance(id)
  const [box, setBox] = useState(null)
  const [reported, setReported] = useState(null)
  const now = useNow(5000)
  const admin = canReach(operator?.role, 'enroll')
  const reload = () => load(true)
  const close = () => setBox(null)

  if (view.status === 'loading') {
    return (
      <>
        <PageHeader title={t('instances:list.title')} />
        <EmptyState role="status">{t('common:loading')}</EmptyState>
      </>
    )
  }
  if (view.status === 'notFound' || view.status === 'error') {
    return (
      <>
        <PageHeader title={t('instances:inst.loadError')} />
        <EmptyState
          role="alert"
          actions={view.status === 'error' ? <button type="button" className="btn" onClick={retry}>{t('instances:fleet.retry')}</button> : <Link className="btn" to="/instances">{t('instances:list.title')}</Link>}
        >
          {view.status === 'notFound' ? t('instances:inst.notFound') : view.httpStatus ? t('instances:fleet.loadErrorCause', { status: view.httpStatus, request: `GET /api/v1/instances/${id}` }) : null}
        </EmptyState>
      </>
    )
  }

  const { instance, state, history, posture } = view
  const env = envOf(instance)
  const others = (instance.labels || []).filter((l) => !l.startsWith('env:'))
  const lead = (
    <>
      <span className="mono">{bounded(instance.url, 200)}</span>
      {env ? ` · ${envName(t, env)}` : ''}
      {others.length ? ` · ${others.join(' · ')}` : ''}
      <LastPoll state={state} now={now} />
    </>
  )
  const actions = (
    <>
      {POLLERS.has(operator?.role) ? <PollNow id={instance.id} onPolled={reload} /> : null}
      <a className="btn pri" href={instance.url} target="_blank" rel="noopener noreferrer" data-open-ui>
        <Icon name="ext" />
        {t('instances:inst.openUi')}
      </a>
      {admin ? <MoreMenu name={instance.name} onEdit={() => setBox('edit')} onRemove={() => setBox('remove')} /> : null}
    </>
  )
  return (
    <>
      <DetailHeader name={bounded(instance.name, 120)} state={state?.state} lead={lead} actions={actions} />
      <Banner state={state} now={now} onReview={admin ? () => setBox('tls') : null} />
      <div className="grid g2 inst-grid">
        <div className="stack-v">
          <Posture posture={posture} instance={instance} state={state} now={now} />
          <Nodes instance={instance} state={state} now={now} />
          <Checks state={state} />
        </div>
        <div className="stack-v">
          <Identity instance={instance} state={state} />
          <ConsoleLink instance={instance} now={now} onReplaceKey={admin ? () => setBox('key') : null} />
          <History history={history} now={now} />
        </div>
      </div>
      {admin ? (
        <>
          <EditInstance open={box === 'edit'} instance={instance} onClose={close} onSaved={(data) => { reload(); if (data?.key_erased || (data && !data.has_key)) setBox('key') }} />
          <ReplaceKey
            open={box === 'key'}
            instance={instance}
            onClose={close}
            onSaved={reload}
            onReviewCertificate={() => setBox('tls')}
            onReviewIdentity={(id) => { setReported(id); setBox('identity') }}
          />
          <ReviewCertificate open={box === 'tls'} instance={instance} onClose={close} onTrusted={reload} />
          <ReviewIdentity open={box === 'identity'} instance={instance} reported={reported} onClose={close} onAccepted={reload} onRemove={() => setBox('remove')} />
          <RemoveInstance open={box === 'remove'} instance={instance} onClose={close} onRemoved={() => navigate('/instances')} />
        </>
      ) : null}
    </>
  )
}

/** The page's heading as the mockup draws it: crumb, name and state pill, address and labels, actions. */
function DetailHeader({ name, state, lead, actions }) {
  const { t } = useTranslation()
  useEffect(() => {
    document.title = t('shell:tabTitle', { page: name })
  }, [t, name])
  return (
    <div className="head">
      <div>
        <Crumb />
        <h1>
          {name} <StatePill state={state} />
        </h1>
        <p>{lead}</p>
      </div>
      <div className="acts">{actions}</div>
    </div>
  )
}

function Crumb() {
  const { t } = useTranslation()
  return (
    <Link className="crumb" to="/instances">
      <Icon name="left" />
      {t('instances:list.title')}
    </Link>
  )
}
