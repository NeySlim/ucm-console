import { useTranslation } from 'react-i18next'
import Card from '../../components/Card.jsx'
import { CopyButton } from './parts.jsx'
import { bounded, databaseText, dataOf, familyOf, familyText, modeText, versionOf } from './data.js'

const ABSENT = '–'

/** What the instance said of itself at its last answer: version, installation, mode, database, FIPS, ID. */
export default function Identity({ instance, state }) {
  const { t } = useTranslation()
  const data = dataOf(state)
  const version = versionOf(data, instance)
  const channel = typeof data?.update_channel === 'string' ? data.update_channel : null
  const fips = data?.fips && typeof data.fips === 'object' ? data.fips : null
  const ident = (typeof data?.instance_id === 'string' && data.instance_id) || instance.instance_id || null
  let fipsText = ABSENT
  if (fips && typeof fips.requested === 'boolean') {
    if (!fips.requested) fipsText = t('instances:identity.fipsOff')
    else fipsText = fips.active ? t('instances:identity.fipsActive') : t('posture:phrase.fipsInactive')
  }
  return (
    <Card title={t('instances:identity.title')} data-card="identity">
      <dl className="kv">
        <dt>{t('instances:identity.version')}</dt>
        <dd className="mono">
          {version ? bounded(version, 40) : ABSENT}
          {channel ? ` · ${channel === 'stable' ? t('instances:identity.stableChannel') : bounded(channel, 40)}` : ''}
        </dd>
        <dt>{t('instances:identity.installation')}</dt>
        <dd>{familyText(t, familyOf(data)) ?? ABSENT}</dd>
        <dt>{t('instances:identity.mode')}</dt>
        <dd>{data ? modeText(t, data, instance) : ABSENT}</dd>
        <dt>{t('instances:identity.database')}</dt>
        <dd>{databaseText(data) ?? ABSENT}</dd>
        <dt>{t('instances:identity.fips')}</dt>
        <dd>{fipsText}</dd>
        <dt>{t('instances:identity.instanceId')}</dt>
        <dd className="mono copyable">
          {ident ? (
            <>
              <span>{bounded(ident, 64)}</span>
              <CopyButton value={ident} what={t('instances:identity.instanceId')} />
            </>
          ) : (
            ABSENT
          )}
        </dd>
      </dl>
    </Card>
  )
}
