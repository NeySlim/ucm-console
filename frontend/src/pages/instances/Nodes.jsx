import { useTranslation } from 'react-i18next'
import Ago from '../../components/Ago.jsx'
import Card from '../../components/Card.jsx'
import DataTable from '../../components/DataTable.jsx'
import { VerdictMark } from '../../components/Verdict.jsx'
import { hostOf } from '../enroll/format.js'
import { bounded, dataOf, familyText, isHa, nodesOf } from './data.js'

// A stopped node is a clean stop: neutral, never to act on; a stale one is late, to watch (B8 rule)
const NODE_STATE = {
  current: ['ok', 'instances:nodes.current'],
  late: ['warn', 'instances:nodes.late'],
  stopped: ['na', 'instances:nodes.stopped'],
}
const nodeState = (n) => (n.stopped === true ? 'stopped' : n.stale === true ? 'late' : 'current')

/** The nodes of a cluster as the instance reports them, or the sentence of a single node. */
export default function Nodes({ instance, state, now }) {
  const { t } = useTranslation()
  const data = dataOf(state)
  const nodes = nodesOf(data)
  let body
  if (!data) {
    body = <div className="body muted">{t('instances:notRead')}</div>
  } else if (!isHa(data, instance) || !nodes) {
    const node = (typeof data.mode?.node_id === 'string' && data.mode.node_id) || hostOf(instance.url)
    body = <div className="body">{isHa(data, instance) ? t('instances:notRead') : t('instances:nodes.single', { node: bounded(node, 64) })}</div>
  } else {
    const columns = [
      {
        key: 'node',
        label: t('instances:nodes.colNode'),
        render: (n) => (
          <>
            <span className="nm mono">{bounded(n.node_id, 64)}</span>
            {n.node_id === nodes.answeredBy ? <span className="answered">{t('instances:nodes.answered')}</span> : null}
          </>
        ),
      },
      { key: 'role', label: t('instances:nodes.colRole'), className: 'nw', render: (n) => (n.leader === true ? t('instances:nodes.leader') : t('instances:nodes.follower')) },
      {
        key: 'state',
        label: t('instances:col.state'),
        className: 'nw',
        render: (n) => {
          const [tone, label] = NODE_STATE[nodeState(n)]
          return (
            <span className="node-state" data-node-state={nodeState(n)}>
              <VerdictMark value={tone} label={t(label)} />
              <span>{t(label)}</span>
            </span>
          )
        },
      },
      { key: 'version', label: t('instances:col.version'), render: (n) => <span className="mono">{n.version ? bounded(n.version, 40) : '–'}</span> },
      { key: 'heartbeat', label: t('instances:nodes.colHeartbeat'), className: 'nw', render: (n) => (n.heartbeat_at ? <Ago at={n.heartbeat_at} now={now} /> : '–') },
      { key: 'package', label: t('instances:nodes.colPackage'), className: 'nw', render: (n) => familyText(t, n.package_family) ?? '–' },
    ]
    body = <DataTable columns={columns} rows={nodes.nodes} rowKey={(n, i) => `${n.node_id}:${i}`} caption={t('instances:nodes.title')} />
  }
  return (
    <Card title={t('instances:nodes.title')} foot={t('instances:nodes.lead')} flush data-card="nodes" id="nodes">
      {body}
    </Card>
  )
}
