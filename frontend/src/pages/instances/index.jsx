import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import EmptyState from '../../components/EmptyState.jsx'
import PageHeader from '../../components/PageHeader.jsx'
import { AddEntry, InstanceActions } from '../enroll/Actions.jsx'

// Placeholder of the shell lot, with the add entry and the boxes of the enrolment lot: the lot that owns this
// zone replaces it with the fleet and the instance page, which open the same boxes
export default function Instances() {
  const { t } = useTranslation()
  const [list, setList] = useState({ status: 'loading', items: [] })
  const load = useCallback(
    () =>
      api.get('/instances').then(
        (data) => setList({ status: 'ready', items: Array.isArray(data?.instances) ? data.instances : [] }),
        () => setList({ status: 'error', items: [] }),
      ),
    [],
  )
  useEffect(() => {
    load()
  }, [load])
  return (
    <>
      <PageHeader title={t('shell:nav.instances')} actions={<AddEntry />} />
      {list.status === 'loading' ? <EmptyState>{t('common:loading')}</EmptyState> : null}
      {list.status === 'error' ? <EmptyState role="alert">{t('common:loadError')}</EmptyState> : null}
      {list.items.length ? (
        <ul className="inst-list">
          {list.items.map((x) => (
            <li key={x.id} data-instance={x.name}>
              <span>
                <b className="nm">{x.name}</b>
                <span className="sub">{x.url}</span>
              </span>
              <InstanceActions instance={x} onChanged={load} />
            </li>
          ))}
        </ul>
      ) : null}
    </>
  )
}
