import { Link } from 'react-router'
import { useTranslation } from 'react-i18next'
import Card from '../../components/Card.jsx'
import DataTable from '../../components/DataTable.jsx'
import EmptyState from '../../components/EmptyState.jsx'
import PageHeader from '../../components/PageHeader.jsx'
import Verdict from '../../components/Verdict.jsx'
import { toneOf, useScopedGet } from '../expiry/shared.js'
import { familyText } from '../instances/data.js'
import { phrase } from '../overview/posture.js'
import { hostOf } from '../enroll/format.js'
import '../../styles/views.css'

const ENGINES = { sqlite: 'SQLite', postgresql: 'PostgreSQL', postgres: 'PostgreSQL', mysql: 'MySQL', mariadb: 'MariaDB' }

function packageText(t, family) {
  if (!family) return '–'
  if (family === 'docker') return familyText(t, 'container')
  return /^rpm$/.test(family) ? family.toUpperCase() : familyText(t, family)
}

function databaseText(database) {
  if (!database?.engine) return '–'
  const name = ENGINES[database.engine] ?? database.engine
  return database.server_version ? `${name} ${database.server_version}` : name
}

/** The phrase of a version verdict: the table's own words, else the posture phrase of its code. */
function verdictText(t, row) {
  if (row.code === 'version_unsupported') return t('posture:versions.tooOld')
  if (row.code === 'version_current') return t('posture:versions.upToDate')
  if (row.code === 'version_behind' && row.params?.behind === 1) return t('posture:versions.available', { current: row.params.current })
  if (row.code === 'version_behind' && row.params?.behind === 2) return t('posture:versions.twoBehind')
  return phrase(t, { verdict: row.verdict, code: row.code, params: row.params })
}

/** Where the current release comes from; the instance is named only when the server names it (in scope). */
function sourceText(t, current) {
  if (current.source === 'announced') {
    return current.name ? t('posture:versions.sourceAnnounced', { name: current.name }) : t('posture:versions.sourceAnnouncedHidden')
  }
  return current.name ? t('posture:versions.sourceRunning', { name: current.name }) : t('posture:versions.sourceRunningHidden')
}

/** Instances per version read at the last poll, newest first, the current one marked; the others apart. */
function Distribution({ distribution, current }) {
  const { t } = useTranslation()
  const known = distribution.filter((d) => d.version).sort((a, b) => b.version.localeCompare(a.version, 'en', { numeric: true }))
  const unknown = distribution.filter((d) => !d.version)
  const shown = [...known, ...unknown]
  const shade = (i, version) => (version ? `var(--h${Math.max(1, 4 - i)})` : 'var(--h0)')
  return (
    <>
      <div className="dist" role="img" aria-label={t('posture:versions.byVersion')}>
        {shown.map((d, i) => (
          <i key={d.version ?? '-'} style={{ flex: d.instances, background: shade(i, d.version) }} title={`${d.version ?? t('common:verdict.na')} : ${d.instances}`} />
        ))}
      </div>
      <div className="legend dist-legend">
        {shown.map((d, i) => (
          <span key={d.version ?? '-'} data-version={d.version ?? ''}>
            <i className="swatch" style={{ background: shade(i, d.version) }} />
            <b className="mono">{d.version ?? t('common:verdict.na')}</b>
            {t('posture:versions.instances', { count: d.instances })}
            {d.version && current.has(d.version) ? ` · ${t('posture:versions.current')}` : ''}
          </span>
        ))}
      </div>
    </>
  )
}

/** Versions: which release runs where across the scope, against the current release of each channel. */
export default function Versions() {
  const { t } = useTranslation()
  const [state, reload] = useScopedGet('/posture/versions')
  const data = state.status === 'ready' ? state.data : null
  const rows = Array.isArray(data?.versions) ? data.versions : []
  const channels = Object.entries(data?.current ?? {})
  const currents = new Set(channels.map(([, c]) => c.version))

  // the current release is information: no action of this page starts from it
  const aside = channels.length ? (
    <span className="current-release">
      {channels.map(([channel, c]) => (
        <span key={channel} title={sourceText(t, c)} data-channel={channel}>
          {t('posture:versions.currentRelease', { version: channels.length > 1 ? `${c.version} (${channel})` : c.version })}
        </span>
      ))}
    </span>
  ) : null

  const columns = [
    {
      key: 'instance',
      label: t('posture:versions.colInstance'),
      render: (r) => (
        <>
          <Link className="nm" to={`/instances/${r.instance_id}`}>
            {r.name}
          </Link>
          <span className="sub">{hostOf(r.url)}</span>
        </>
      ),
    },
    { key: 'version', label: t('posture:versions.colVersion'), render: (r) => <span className="mono">{r.version ?? '–'}</span> },
    { key: 'verdict', label: t('posture:versions.colVerdict'), render: (r) => <Verdict value={toneOf(r.verdict)}>{verdictText(t, r)}</Verdict> },
    { key: 'package', label: t('posture:versions.colPackage'), render: (r) => packageText(t, r.package) },
    { key: 'database', label: t('posture:versions.colDatabase'), render: (r) => databaseText(r.database) },
  ]

  return (
    <>
      <PageHeader title={t('posture:versions.title')} lead={t('posture:versions.lead')} />
      {state.status === 'loading' ? <EmptyState>{t('common:loading')}</EmptyState> : null}
      {state.status === 'error' ? (
        <EmptyState role="alert" actions={<button type="button" className="btn" onClick={reload}>{t('posture:views.retry')}</button>}>
          {t('common:loadError')}
        </EmptyState>
      ) : null}
      {data ? (
        <div className="stack-v">
          <Card title={t('posture:versions.releases')} aside={aside}>
            <Distribution distribution={Array.isArray(data.distribution) ? data.distribution : []} current={currents} />
          </Card>
          <Card title={t('posture:versions.table')} flush>
            <DataTable
              columns={columns}
              rows={rows}
              rowKey={(r) => r.instance_id}
              caption={t('posture:versions.table')}
              empty={<EmptyState>{t('posture:views.noInstance')}</EmptyState>}
            />
          </Card>
        </div>
      ) : null}
    </>
  )
}
