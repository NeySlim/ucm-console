import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../../api/client.js'
import Card from '../../../components/Card.jsx'
import EmptyState from '../../../components/EmptyState.jsx'
import Icon from '../../../components/Icon.jsx'
import AdminHeader from '../parts/AdminHeader.jsx'
import { registerSection } from './registry.js'

const ROLES = [
  ['console_admin', 'admin:role.console_admin', 'admin:role.console_adminDesc'],
  ['fleet_operator', 'admin:role.fleet_operator', 'admin:role.fleet_operatorDesc'],
  ['fleet_viewer', 'admin:role.fleet_viewer', 'admin:role.fleet_viewerDesc'],
]
// the server's actions of this version and their words; an action of a later phase is not rendered
const ACTIONS = {
  'fleet.read': 'admin:roles.aRead',
  'instance.open': 'admin:roles.aOpen',
  'instances.manage': 'admin:roles.aAdd',
  'instances.trust': 'admin:roles.aTls',
  'console.administer': 'admin:roles.aOperators',
  'fleet.export': 'admin:roles.aExport',
  'alerts.acknowledge': 'admin:roles.aAck',
  'audit.read': 'admin:roles.aAudit',
}
const CELLS = {
  yes: ['s-ok', 'check', 'admin:roles.yes'],
  in_scope: ['s-warn', 'shield', 'admin:roles.inScope'],
  no: ['s-na', 'x', 'admin:roles.no'],
}

function Cell({ value }) {
  const { t } = useTranslation()
  const [tone, icon, key] = CELLS[value] || CELLS.no
  return (
    <span className="role-cell">
      <span className={`st ${tone}`}>
        <Icon name={icon} />
      </span>
      {t(key)}
    </span>
  )
}

/** Roles and scopes, read only: the three fixed roles and what each may do, as the server's matrix says. */
export default function Roles() {
  const { t } = useTranslation()
  const [matrix, setMatrix] = useState({ status: 'loading', actions: [] })
  useEffect(() => {
    let live = true
    api.get('/roles', { scope: false }).then(
      (data) => live && setMatrix({ status: 'ready', actions: (data?.actions || []).filter((a) => a.phase === 1 && ACTIONS[a.action]) }),
      () => live && setMatrix({ status: 'error', actions: [] }),
    )
    return () => {
      live = false
    }
  }, [])

  return (
    <>
      <AdminHeader />
      <div className="stack-v">
        <Card title={t('admin:roles.title')}>
          <p className="muted admin-lead">{t('admin:roles.lead')}</p>
          <ul className="role-list">
            {ROLES.map(([role, name, desc]) => (
              <li key={role}>
                <b>{t(name)}</b>
                <span className="muted">{t(desc)}</span>
              </li>
            ))}
          </ul>
        </Card>
        <Card title={t('admin:roles.matrix')} flush>
          {matrix.status === 'loading' ? <EmptyState>{t('common:loading')}</EmptyState> : null}
          {matrix.status === 'error' ? <EmptyState role="alert">{t('common:loadError')}</EmptyState> : null}
          {matrix.status === 'ready' ? (
            <div className="scroll">
              <table className="tbl role-matrix">
                <caption className="sr-only">{t('admin:roles.matrix')}</caption>
                <thead>
                  <tr>
                    <th scope="col">{t('admin:roles.colAction')}</th>
                    {ROLES.map(([role, name]) => (
                      <th key={role} scope="col">{t(name)}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {matrix.actions.map((a) => (
                    <tr key={a.action}>
                      <th scope="row">{t(ACTIONS[a.action])}</th>
                      {ROLES.map(([role, name]) => (
                        <td key={role}>
                          {/* on a phone the columns stack: each answer carries its role, which the header says otherwise */}
                          <span className="role-of" aria-hidden="true">{t(name)}</span>
                          <Cell value={a.allowed?.[role]} />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </Card>
      </div>
    </>
  )
}

registerSection({ id: 'roles', order: 20, title: 'admin:admin.roles', text: 'admin:admin.rolesText', Component: Roles })
