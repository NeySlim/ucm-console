import { useTranslation } from 'react-i18next'
import Tile from '../../components/Tile.jsx'
import { worstOf } from './posture.js'

function Figure({ value, of }) {
  const { t } = useTranslation()
  return (
    <>
      {value ?? '–'} {of != null ? <small>{t('overview:tiles.of', { count: of })}</small> : null}
    </>
  )
}

/**
 * The four tiles of the MVP, every figure as the server gave it: `tiles` of GET /posture/overview, `answering`
 * (the collector's `instances` of the same scope) and its `versions`.
 */
export default function Tiles({ tiles, answering, versions }) {
  const { t } = useTranslation()
  const dims = tiles?.by_dimension || {}
  const expiry = dims.expiry
  // over the instances whose backup was read, as on the Backups page
  const backup = dims.backup
  const version = dims.version
  const releases = Object.values(versions?.current || {}).map((c) => c?.version).filter((v) => typeof v === 'string' && v)

  let answerSub = null
  let answerVerdict = 'na'
  if (answering && Number.isFinite(answering.answering) && Number.isFinite(answering.total)) {
    const off = answering.total - answering.answering
    answerSub = off > 0 ? t('overview:tiles.toLookAt', { count: off }) : t('overview:tiles.allAnswer')
    answerVerdict = off > 0 ? 'bad' : 'ok'
  }

  const ca90 = expiry?.action ?? 0
  const caWatch = expiry?.watch ?? 0
  // the phrase says what the glyph says (worstOf): a watch is named, and nothing within 90 days is only said of
  // what was read; unread instances without a finding read "Not read"
  const caSub = ca90 > 0
    ? t('overview:tiles.ca90', { count: ca90 })
    : caWatch > 0 ? t('overview:tiles.caWatch', { count: caWatch })
      : (expiry?.unread ?? 0) > 0 ? t('posture:phrase.notRead') : t('overview:tiles.noneWithin90')
  // active CAs of the fresh answers; none read is no figure, never zero
  const cas = tiles?.authorities?.read > 0 ? tiles.authorities.active : null
  // the server's figure over the versions read at the last poll, as the Versions card counts them; the rest apart
  const unread = Number.isFinite(versions?.unread) ? versions.unread : 0
  const releaseSub = !releases.length ? null
    : unread > 0 ? t('overview:tiles.currentReleaseUnread', { version: releases.join(', '), count: unread })
      : t('overview:tiles.currentRelease', { version: releases.join(', ') })
  return (
    <div className="tiles">
      <Tile
        label={t('overview:tiles.answering')}
        value={<Figure value={answering?.answering} of={answering?.total ?? null} />}
        sub={answerSub}
        verdict={answerSub ? answerVerdict : null}
        to="/instances"
      />
      <Tile
        label={t('overview:tiles.authorities')}
        value={<Figure value={cas} />}
        sub={caSub}
        verdict={worstOf(expiry)}
        to="/expiry"
      />
      <Tile
        label={t('overview:tiles.backups')}
        value={<Figure value={backup?.ok} of={backup ? (backup.ok ?? 0) + (backup.watch ?? 0) + (backup.action ?? 0) : null} />}
        sub={t('overview:tiles.objectivePerLabel')}
        verdict={worstOf(backup)}
        to="/backups"
      />
      <Tile
        label={t('overview:tiles.release')}
        value={<Figure value={versions?.on_current} of={versions?.read ?? null} />}
        sub={releaseSub}
        verdict={worstOf(version)}
        to="/versions"
      />
    </div>
  )
}
