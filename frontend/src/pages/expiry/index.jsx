import { Link, useSearchParams } from 'react-router'
import { useTranslation } from 'react-i18next'
import Card from '../../components/Card.jsx'
import DataTable from '../../components/DataTable.jsx'
import EmptyState from '../../components/EmptyState.jsx'
import Icon from '../../components/Icon.jsx'
import PageHeader from '../../components/PageHeader.jsx'
import { VerdictMark } from '../../components/Verdict.jsx'
import Horizon from './Horizon.jsx'
import { KINDS, objectText, whenText } from './lines.js'
import { urgencyOf } from './urgency.js'
import { useScopedGet } from './shared.js'
import '../../styles/views.css'

const HORIZONS = [
  [30, 'posture:expiry.h30'],
  [90, 'posture:expiry.h90'],
  [365, 'posture:expiry.h365'],
]
const DEFAULT_HORIZON = 90
const KIND_NAME = Object.fromEntries(KINDS)
// the server says where a renewal is done, not how: "on the instance" may be by hand or by ACME
const RENEWAL = { on_the_instance: 'posture:expiry.renewalOnInstance', by_hand_on_the_instance: 'posture:expiry.renewalByHand' }

/** Expiry: what stops working on a date within the chosen horizon, across the chosen scope, soonest first. */
export default function Expiry() {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  const asked = Number(params.get('horizon'))
  const horizon = HORIZONS.some(([d]) => d === asked) ? asked : DEFAULT_HORIZON
  const [state, reload] = useScopedGet('/posture/expiry', { horizon })
  const lines = state.status === 'ready' && Array.isArray(state.data?.expiries) ? state.data.expiries : []

  const columns = [
    { key: 'object', label: t('posture:expiry.colObject'), render: (l) => <b className="strong">{objectText(t, l)}</b> },
    { key: 'kind', label: t('posture:expiry.colKind'), render: (l) => t(KIND_NAME[l.kind] ?? 'posture:expiry.kindTls') },
    {
      key: 'instance',
      label: t('posture:expiry.colInstance'),
      render: (l) => (
        <Link className="chip" to={`/instances/${l.instance_id}`}>
          <b>{l.name}</b>
        </Link>
      ),
    },
    {
      key: 'expires',
      label: t('posture:expiry.colExpires'),
      className: 'rg',
      render: (l) => (
        <>
          {/* a CA date from a state not read again is the last one known: never shown as current */}
          {l.kind === 'ca' && l.fresh === false ? <><VerdictMark value="na" />{' '}</> : null}
          <time className={`strong ${urgencyOf(l.kind, l.days) ? `t-${urgencyOf(l.kind, l.days)}` : ''}`.trim()} dateTime={l.expires_at} title={l.expires_at}>
            {whenText(t, l.days)}
          </time>
        </>
      ),
    },
    { key: 'renewal', label: t('posture:expiry.colRenewal'), render: (l) => <span className="muted">{RENEWAL[l.renewal] ? t(RENEWAL[l.renewal]) : '–'}</span> },
  ]

  return (
    <>
      <PageHeader
        title={t('posture:expiry.title')}
        lead={t('posture:expiry.lead')}
        actions={
          <>
            <span className="seg" role="group" aria-label={t('posture:expiry.horizon')}>
              {HORIZONS.map(([d, name]) => (
                <Link key={d} to={{ search: `?horizon=${d}` }} className={d === horizon ? 'on' : ''} aria-current={d === horizon ? 'true' : undefined}>
                  {t(name)}
                </Link>
              ))}
            </span>
            <Link className="btn" to="/reports?kind=expiry_forecast">
              <Icon name="file" />
              {t('posture:expiry.report')}
            </Link>
          </>
        }
      />
      {state.status === 'loading' ? <EmptyState>{t('common:loading')}</EmptyState> : null}
      {state.status === 'error' ? (
        <EmptyState role="alert" actions={<button type="button" className="btn" onClick={reload}>{t('posture:views.retry')}</button>}>
          {t('common:loadError')}
        </EmptyState>
      ) : null}
      {state.status === 'ready' ? (
        <div className="stack-v">
          <Card title={t('posture:expiry.horizon')} aside={t('posture:expiry.covers')}>
            <Horizon lines={lines} maxd={horizon} />
          </Card>
          <Card title={t('posture:expiry.list')} aside={<span className="num">{lines.length}</span>} flush>
            <DataTable
              columns={columns}
              rows={lines}
              rowKey={(l) => `${l.instance_id}:${l.kind}`}
              caption={t('posture:expiry.list')}
              empty={<EmptyState>{t('posture:expiry.empty')}</EmptyState>}
            />
          </Card>
        </div>
      ) : null}
    </>
  )
}
