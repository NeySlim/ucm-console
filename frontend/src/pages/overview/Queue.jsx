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

/**
 * "To handle": the queue of B8, one line per cause in the server's order (urgency, then age). An empty queue
 * says "Not read" while `unread` (something of the scope was not read): nothing found is not "in order".
 */
export default function Queue({ lines, unread = false, now: given, onChanged }) {
  const { t } = useTranslation()
  const tick = useNow(60000)
  const now = given ?? tick
  const items = Array.isArray(lines) ? lines : []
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
          items.map((line) => {
            const shown = cause(t, line, now)
            const age = shortAge(t, sinceSeconds(line.since, now))
            const key = `${line.instance_id}:${line.dimension}:${line.nature}`
            return (
              <li key={key} data-cause={key}>
                <VerdictMark value={GLYPH[line.verdict] ?? 'na'} />
                <div>
                  <div className="w">{shown.title}</div>
                  {shown.detail ? <div className="d">{shown.detail}</div> : null}
                  <div className="m">
                    <Chips items={[{ key: line.instance_id, value: line.name, to: `/instances/${line.instance_id}` }]} />
                    {age ? <span>{t('overview:queue.for', { age })}</span> : null}
                  </div>
                </div>
                {shown.action.review ? (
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
