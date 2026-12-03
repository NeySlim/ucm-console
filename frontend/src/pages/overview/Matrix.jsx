import { Link } from 'react-router'
import { useTranslation } from 'react-i18next'
import { useNow } from '../../components/Ago.jsx'
import DataTable from '../../components/DataTable.jsx'
import Icon from '../../components/Icon.jsx'
import { VERDICTS, VERDICT_LABEL, VerdictMark } from '../../components/Verdict.jsx'
import { groupRows } from '../instances/data.js'
import { DIMENSIONS, glyphOf, phrase, viewOf } from './posture.js'

/**
 * "Posture by instance": one row per instance of the scope, the six dimensions of the MVP (revocation is not
 * drawn, INDEX choice 6) in the server's order, grouped as the instance list groups them (translated environment,
 * same order); a cell opens the fleet view of its dimension, a name its page.
 */
export default function Matrix({ dimensions, rows, hosts, now: given }) {
  const { t } = useTranslation()
  const tick = useNow(60000)
  const now = given ?? tick
  const shown = (Array.isArray(dimensions) ? dimensions : []).filter((d) => DIMENSIONS[d])
  const columns = [
    {
      key: 'instance',
      label: t('overview:matrix.instance'),
      render: (r) => (
        <>
          <Link className="nm" to={`/instances/${r.instance_id}`}>{r.name}</Link>
          {hosts?.[r.instance_id] ? <span className="sub">{hosts[r.instance_id]}</span> : null}
        </>
      ),
    },
    ...shown.map((d) => ({
      key: d,
      className: 'c',
      label: (
        <>
          <Icon name={DIMENSIONS[d].icon} />
          <span>{t(DIMENSIONS[d].label)}</span>
        </>
      ),
      render: (r) => {
        const judged = r.dimensions?.[d]
        const sentence = t('overview:matrix.cell', { dimension: t(DIMENSIONS[d].label), phrase: phrase(t, judged, now) })
        return (
          <Link to={viewOf(d, r.instance_id)} data-dimension={d}>
            <VerdictMark value={glyphOf(judged)} label={sentence} />
          </Link>
        )
      },
    })),
  ]
  return (
    <DataTable
      columns={columns}
      rows={groupRows(t, Array.isArray(rows) ? rows : [], 'env')}
      rowKey={(r) => r.instance_id}
      stack={false}
      className="matrix"
      caption={t('overview:matrix.title')}
    />
  )
}

/** The four verdicts with their glyph and name, under the matrix. */
export function Legend() {
  const { t } = useTranslation()
  return (
    <div className="legend">
      {VERDICTS.map((v) => (
        <span key={v}>
          <VerdictMark value={v} />
          {t(VERDICT_LABEL[v])}
        </span>
      ))}
    </div>
  )
}
