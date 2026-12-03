import { useTranslation } from 'react-i18next'
import Ago from '../../components/Ago.jsx'
import Card from '../../components/Card.jsx'
import DataTable from '../../components/DataTable.jsx'
import StatePill from './StatePill.jsx'
import { bounded } from './data.js'

/** The state transitions the collector recorded on the retention window, newest first. */
export default function History({ history, now }) {
  const { t } = useTranslation()
  const rows = Array.isArray(history?.transitions) ? history.transitions : []
  const columns = [
    { key: 'at', label: t('instances:history.colWhen'), className: 'nw', render: (r) => <Ago at={r.at} now={now} /> },
    { key: 'from', label: t('instances:history.colFrom'), render: (r) => (r.from ? <StatePill state={r.from} /> : '–') },
    { key: 'to', label: t('instances:history.colTo'), render: (r) => <StatePill state={r.to} /> },
    { key: 'cause', label: t('instances:history.colCause'), render: (r) => <span className="mono">{r.cause ? bounded(r.cause, 64) : '–'}</span> },
  ]
  return (
    <Card title={t('instances:history.title')} flush data-card="history">
      <DataTable
        className="inst-history"
        columns={columns}
        rows={rows}
        rowKey={(r, i) => `${r.at}:${i}`}
        caption={t('instances:history.title')}
        empty={<div className="body muted">{t('instances:history.empty')}</div>}
      />
    </Card>
  )
}
