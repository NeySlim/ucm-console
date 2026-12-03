import { render, screen, within } from '@testing-library/react'
import i18n from '../../i18n/index.js'
import Nodes from './Nodes.jsx'
import { modeText } from './data.js'
import { NOW, answer, instance, iso, stateView } from './testing.js'

const node = (id, extra) => ({ node_id: id, leader: false, stopped: false, stale: false, version: '3.5', heartbeat_at: iso(20), package_family: 'rpm-el9', ...extra })
const CLUSTER = answer({
  mode: {
    ha: true,
    node_id: 'node-a',
    nodes: [node('node-a', { leader: true }), node('node-b'), node('node-c', { stale: true, heartbeat_at: iso(42 * 60) }), node('node-d', { stopped: true })],
  },
})

function show(data) {
  render(<Nodes instance={instance(9, 'Lab cluster', ['env:lab'], { ha: true })} state={stateView('degraded', { data })} now={NOW} />)
  return screen.getByRole('heading', { name: 'Cluster nodes' }).closest('section')
}

const row = (card, id) => within(card).getByText(id).closest('tr')

describe('Nodes', () => {
  it('leader, follower, late and stopped nodes', () => {
    const card = show(CLUSTER)
    expect(within(row(card, 'node-a')).getByText('Leader')).toBeInTheDocument()
    expect(within(row(card, 'node-a')).getByText('answered the last poll')).toBeInTheDocument()
    expect(within(row(card, 'node-b')).getByText('Follower')).toBeInTheDocument()
    expect(within(row(card, 'node-b')).queryByText('answered the last poll')).toBeNull()
    expect(row(card, 'node-a').querySelector('[data-node-state]').dataset.nodeState).toBe('current')
    expect(within(row(card, 'node-c')).getByText('Late')).toBeInTheDocument()
    expect(within(row(card, 'node-c')).getByText('42 min ago')).toBeInTheDocument()
    expect(row(card, 'node-c').querySelector('[data-verdict]').dataset.verdict).toBe('warn')
    expect(within(row(card, 'node-d')).getByText('Stopped')).toBeInTheDocument()
    expect(within(row(card, 'node-b')).getByText('RPM (EL 9)')).toBeInTheDocument()
    expect(within(card).getByText('Read from the instance’s state route through its load balancer. Starting or stopping a node needs the host agent.')).toBeInTheDocument()
  })

  it('a stopped node is neutral and out of the count', () => {
    const card = show(CLUSTER)
    const stopped = row(card, 'node-d').querySelector('[data-verdict]')
    expect(stopped.dataset.verdict).toBe('na')
    expect(stopped.dataset.verdict).not.toBe('warn')
    expect(stopped.dataset.verdict).not.toBe('bad')
    // four nodes, one stopped cleanly: three counted, one of them late
    expect(modeText(i18n.t, CLUSTER, null)).toBe('HA, 3 nodes, 1 late')
    const allUp = answer({ mode: { ...CLUSTER.mode, nodes: CLUSTER.mode.nodes.map((n) => ({ ...n, stale: false })) } })
    expect(modeText(i18n.t, allUp, null)).toBe('HA, 3 nodes')
  })

  it('single node', () => {
    const card = show(answer())
    expect(within(card).getByText('This instance runs on a single node: lab-cluster.example.com.')).toBeInTheDocument()
    expect(card.querySelector('table')).toBeNull()
    document.body.innerHTML = ''
    const named = show(answer({ mode: { ha: false, node_id: 'ucm-1', nodes: null } }))
    expect(within(named).getByText('This instance runs on a single node: ucm-1.')).toBeInTheDocument()
  })
})
