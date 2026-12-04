import { useTranslation } from 'react-i18next'
import { VERDICT_LABEL } from '../../components/Verdict.jsx'

// newest first; the instances whose last poll read no version (null) come last, apart
function order(a, b) {
  if (a.version == null) return 1
  if (b.version == null) return -1
  const pa = String(a.version).replace(/^v/, '').split(/[.-]/).map((n) => parseInt(n, 10))
  const pb = String(b.version).replace(/^v/, '').split(/[.-]/).map((n) => parseInt(n, 10))
  for (let i = 0; i < Math.max(pa.length, pb.length); i += 1) {
    const x = Number.isNaN(pa[i]) || pa[i] === undefined ? -1 : pa[i]
    const y = Number.isNaN(pb[i]) || pb[i] === undefined ? -1 : pb[i]
    if (x !== y) return y - x
  }
  return 0
}

/** "Instances by version": the server's distribution of the versions read at the last poll, the current marked. */
export default function VersionsCard({ versions }) {
  const { t } = useTranslation()
  const rows = (Array.isArray(versions?.distribution) ? versions.distribution : []).filter((d) => d && d.instances > 0).sort(order)
  const current = new Set(Object.values(versions?.current || {}).map((c) => c?.version).filter(Boolean))
  let shade = 4
  const shown = rows.map((d) => {
    const tone = d.version == null ? 'var(--h0)' : `var(--h${Math.max(1, shade--)})`
    const name = d.version == null ? t(VERDICT_LABEL.na) : d.version
    const count = t('overview:versions.count', { count: d.instances })
    const text = `${count}${current.has(d.version) ? ` · ${t('overview:versions.current')}` : ''}`
    return { key: d.version ?? 'unread', tone, name, count: d.instances, text }
  })
  return (
    <>
      <div className="dist" role="img" aria-label={t('overview:versions.byVersion')}>
        {shown.map((s) => <i key={s.key} style={{ flex: s.count, background: s.tone }} title={`${s.name}: ${s.count}`} />)}
      </div>
      <div className="legend ver-legend">
        {shown.map((s) => (
          <span key={s.key} data-version={s.key}>
            <i style={{ background: s.tone }} />
            {s.key === 'unread' ? <b>{s.name}</b> : <b className="mono">{s.name}</b>}
            {s.text}
          </span>
        ))}
      </div>
    </>
  )
}
