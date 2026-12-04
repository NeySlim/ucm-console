import { useState } from 'react'
import { Link } from 'react-router'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import { useNow } from '../../components/Ago.jsx'
import Card from '../../components/Card.jsx'
import Chips from '../../components/Chips.jsx'
import { VerdictMark } from '../../components/Verdict.jsx'
import { canReach } from '../../shell/access.js'
import { useSession } from '../../shell/session.jsx'
import ReviewCertificate from '../enroll/ReviewCertificate.jsx'
import { GLYPH, cause, shortAge } from './posture.js'

const sinceSeconds = (iso, now) => {
  const at = iso ? Date.parse(iso) : NaN
  return Number.isNaN(at) ? null : Math.max(0, (now - at) / 1000)
}

/** The certificate review of IU5, opened in place for whom may confirm a certificate; a link for the others. */
function ReviewAction({ line, action, onChanged }) {
  const { operator } = useSession()
  const [detail, setDetail] = useState(null)
  if (!canReach(operator?.role, 'enroll')) {
    return <Link className="btn sm a" to={action.to}>{action.label}</Link>
  }
  const open = async () => {
    try {
      setDetail(await api.get(`/instances/${line.instance_id}`, { scope: false }))
    } catch {
      onChanged?.()
    }
  }
  return (
    <>
      <button type="button" className="btn sm a" onClick={open}>{action.label}</button>
      {detail ? <ReviewCertificate open instance={detail} onClose={() => setDetail(null)} onTrusted={() => onChanged?.()} /> : null}
    </>
  )
}

// causes whose title carries each instance's own duration: one line per cause, titled by the oldest
const TIMED = new Set(['down', 'safe_mode'])
/** True when `to` leads to instance `id` itself: `/instances/<id>` or `/instances/<id>#…`, never a longer id. */
export const aimedAt = (to, id) => {
  const path = `/instances/${id}`
  const target = String(to ?? '')
  return target === path || target.startsWith(`${path}#`)
}

const startedAgo = (line, now) => sinceSeconds(line.params?.since ?? line.since, now)

/**
 * The server's lines (one per instance and cause) folded into one per cause: same verdict and same words (or,
 * for a timed cause, the same verdict, dimension and nature); kept in the order of each cause's first line, aged
 * by its oldest instance.
 */
function byCause(t, lines, now) {
  const causes = new Map()
  for (const line of lines) {
    const shown = cause(t, line, now)
    const words = TIMED.has(line.nature) ? [] : [shown.title, shown.detail ?? '']
    const key = [line.verdict, line.dimension, line.nature, ...words].join('\u0000')
    const seen = causes.get(key)
    const since = sinceSeconds(line.since, now)
    if (!seen) causes.set(key, { line, shown, lines: [line], since })
    else {
      seen.lines.push(line)
      if (since != null && (seen.since == null || since > seen.since)) seen.since = since
      if (TIMED.has(line.nature) && (startedAgo(line, now) ?? -1) > (startedAgo(seen.oldest ?? seen.line, now) ?? -1)) {
        seen.oldest = line
        seen.shown = cause(t, line, now)
      }
    }
  }
  return [...causes.values()]
}

/**
 * "To handle": the queue of B8, one line per cause in the server's order (urgency, then age), the instances it
 * holds listed on it. An empty queue says "Not read" while `unread` (something of the scope was not read):
 * nothing found is not "in order".
 */
export default function Queue({ lines, unread = false, now: given, onChanged }) {
  const { t } = useTranslation()
  const tick = useNow(60000)
  const now = given ?? tick
  const items = byCause(t, Array.isArray(lines) ? lines : [], now)
  return (
    <Card
      title={t('overview:queue.title')}
      aside={<span className="num">{items.length}</span>}
      foot={t('overview:queue.foot')}
      flush
      aria-label={t('overview:queue.title')}
    >
      <ul className="queue">
        {items.length ? (
          items.map(({ line, shown, lines: held, since }) => {
            const age = shortAge(t, since)
            const many = held.length > 1
            const key = `${held.map((l) => l.instance_id).join(',')}:${line.dimension}:${line.nature}`
            // an action aimed at one instance stays on its line alone; with several, each instance's chip leads to it
            const own = shown.action.review || held.some((l) => aimedAt(shown.action.to, l.instance_id))
            return (
              <li key={key} data-cause={key}>
                <VerdictMark value={GLYPH[line.verdict] ?? 'na'} />
                <div>
                  <div className="w">{shown.title}</div>
                  {shown.detail ? <div className="d">{shown.detail}</div> : null}
                  <div className="m">
                    <Chips items={held.map((l) => ({ key: l.instance_id, value: l.name, to: `/instances/${l.instance_id}` }))} />
                    {many ? <span>{t('overview:queue.instances', { count: held.length })}</span> : null}
                    {age ? <span>{t('overview:queue.for', { age })}</span> : null}
                  </div>
                </div>
                {many && own ? null : shown.action.review ? (
                  <ReviewAction line={line} action={shown.action} onChanged={onChanged} />
                ) : (
                  <Link className="btn sm a" to={shown.action.to}>{shown.action.label}</Link>
                )}
              </li>
            )
          })
        ) : (
          <li>
            <VerdictMark value={unread ? 'na' : 'ok'} />
            <div className="w">{t(unread ? 'posture:phrase.notRead' : 'overview:queue.empty')}</div>
          </li>
        )}
      </ul>
    </Card>
  )
}
