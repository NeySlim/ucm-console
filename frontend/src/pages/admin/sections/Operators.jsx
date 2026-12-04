import { useCallback, useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../../api/client.js'
import Card from '../../../components/Card.jsx'
import Chips from '../../../components/Chips.jsx'
import DataTable from '../../../components/DataTable.jsx'
import Dialog from '../../../components/Dialog.jsx'
import EmptyState from '../../../components/EmptyState.jsx'
import Field from '../../../components/Field.jsx'
import Icon from '../../../components/Icon.jsx'
import StepUpDialog from '../../../components/StepUpDialog.jsx'
import { useSession } from '../../../shell/session.jsx'
import AdminHeader from '../parts/AdminHeader.jsx'
import { formatWhen } from '../parts/format.js'
import ScopeEditor from '../parts/ScopeEditor.jsx'
import { EMPTY_SCOPE, scopeIsEmpty } from '../parts/scope.js'
import { refusalText } from '../parts/refusals.js'
import { registerSection } from './registry.js'

const ROLES = ['console_admin', 'fleet_operator', 'fleet_viewer']
const ROLE_NAME = { console_admin: 'admin:role.console_admin', fleet_operator: 'admin:role.fleet_operator', fleet_viewer: 'admin:role.fleet_viewer' }
const ROLE_DESC = { console_admin: 'admin:role.console_adminDesc', fleet_operator: 'admin:role.fleet_operatorDesc', fleet_viewer: 'admin:role.fleet_viewerDesc' }
// a form refused in the browser: nothing was sent, the field already says why
const NOT_SENT = new Error('refused before sending')
const quiet = { scope: false }

const sameScope = (a, b) => a.kind === b.kind && JSON.stringify([...a.values].sort()) === JSON.stringify([...b.values].sort())

function useOperators() {
  const [data, setData] = useState({ status: 'loading', operators: [], labels: [], instances: [] })
  const load = useCallback(
    () =>
      Promise.allSettled([api.get('/operators', quiet), api.get('/labels', quiet), api.get('/instances', quiet)]).then(([ops, labels, instances]) => {
        if (ops.status !== 'fulfilled') return setData((d) => ({ ...d, status: 'error' }))
        setData({
          status: 'ready',
          operators: Array.isArray(ops.value) ? ops.value : [],
          labels: labels.status === 'fulfilled' ? (labels.value?.labels || []).map((l) => l.name) : [],
          // labels not read have no count: the tab shows none rather than 0
          labelsRead: labels.status === 'fulfilled',
          instances: instances.status === 'fulfilled' ? (instances.value?.instances || []).map((i) => ({ id: i.id, name: i.name })) : [],
        })
      }),
    [],
  )
  useEffect(() => {
    load()
  }, [load])
  return [data, load]
}

/** Operators: the table, the inspector of one operator, creation; every change goes through a fresh code. */
export default function Operators() {
  const { t, i18n } = useTranslation()
  const session = useSession()
  const me = session.operator?.username
  const [data, reload] = useOperators()
  const [query, setQuery] = useState('')
  const [role, setRole] = useState('')
  const [selected, setSelected] = useState(null)
  const [creating, setCreating] = useState(false)
  const [asking, setAsking] = useState(null)
  const [notice, setNotice] = useState(null)
  const [temporary, setTemporary] = useState(null)

  const instanceName = useMemo(() => new Map(data.instances.map((i) => [i.id, i.name])), [data.instances])
  const activeAdmins = data.operators.filter((o) => o.role === 'console_admin' && o.state === 'active').length
  const isLastAdmin = (o) => o.role === 'console_admin' && o.state === 'active' && activeAdmins <= 1
  const q = query.trim().toLowerCase()
  const shown = data.operators.filter(
    (o) => (!role || o.role === role) && (!q || [o.display_name, o.username, o.email].some((v) => String(v || '').toLowerCase().includes(q))),
  )
  const current = data.operators.find((o) => o.id === selected) || null

  const scopeCell = (o) => {
    if (o.role === 'console_admin' || o.scope?.kind === 'all') return t('admin:opc.scopeAll')
    if (!o.scope) return '—'
    if (o.scope.kind === 'labels') return <Chips items={o.scope.values.map((v) => ({ key: v, value: v }))} />
    return <Chips items={o.scope.values.map((v) => ({ key: v, value: instanceName.get(v) ?? `#${v}` }))} />
  }
  const stateCell = (o) =>
    o.state === 'disabled' ? (
      <span className="pill t-na"><Icon name="minus" />{t('admin:ops.disabled')}</span>
    ) : o.locked ? (
      <span className="pill t-warn"><Icon name="key" />{t('admin:ops.locked')}</span>
    ) : (
      <span className="pill t-ok"><Icon name="check" />{t('admin:ops.active')}</span>
    )
  const columns = [
    {
      key: 'name',
      label: t('admin:ops.colName'),
      render: (o) => (
        <button type="button" className="linkish nm" aria-pressed={o.id === selected} onClick={() => setSelected(o.id === selected ? null : o.id)}>
          {o.display_name}
          {o.username === me ? <span className="muted"> ({t('admin:ops.you')})</span> : null}
        </button>
      ),
    },
    { key: 'username', label: t('admin:ops.colUsername'), render: (o) => <span className="mono">{o.username}</span> },
    { key: 'role', label: t('admin:ops.colRole'), render: (o) => t(ROLE_NAME[o.role] || o.role) },
    { key: 'scope', label: t('admin:ops.colScope'), render: scopeCell },
    {
      key: '2fa',
      label: t('admin:ops.col2fa'),
      render: (o) =>
        o.second_factor_enrolled ? (
          <span className="pill t-ok"><Icon name="check" />{t('admin:ops.2faOn')}</span>
        ) : (
          <span className="pill t-warn"><Icon name="clock" />{t('admin:ops.2faPending')}</span>
        ),
    },
    { key: 'state', label: t('admin:ops.colState'), render: stateCell },
    { key: 'last', label: t('admin:ops.colLast'), className: 'nw', render: (o) => (o.last_sign_in_at ? formatWhen(o.last_sign_in_at, i18n.resolvedLanguage) : t('admin:ops.never')) },
  ]

  const ask = (action) => {
    setNotice(null)
    setAsking(action)
  }
  const finished = (result) => {
    const action = asking
    setAsking(null)
    action?.done?.(result)
    reload()
  }
  const failed = (error) => {
    setAsking(null)
    setNotice({ bad: true, text: refusalText(t, error) })
    reload()
  }

  return (
    <>
      <AdminHeader
        counts={data.status === 'ready' ? { operators: data.operators.length, labels: data.labelsRead ? data.labels.length : null } : { operators: null, labels: null }}
        actions={
          <button type="button" className="btn pri" onClick={() => setCreating(true)}>
            <Icon name="plus" />
            {t('admin:ops.create')}
          </button>
        }
      />
      {notice ? (
        <p className={`ui-notice${notice.bad ? ' is-bad' : ' is-good'}`} role={notice.bad ? 'alert' : 'status'}>
          {notice.text}
        </p>
      ) : null}
      {data.status === 'loading' ? <EmptyState>{t('common:loading')}</EmptyState> : null}
      {data.status === 'error' ? <EmptyState role="alert">{t('common:loadError')}</EmptyState> : null}
      {data.status === 'ready' ? (
        <div className={`admin-split${current ? ' open' : ''}`}>
          <Card
            title={t('admin:ops.title')}
            aside={shown.length === data.operators.length ? t('admin:ops.total', { count: data.operators.length }) : t('admin:ops.range', { count: shown.length, total: data.operators.length })}
            flush
          >
            <div className="admin-filters">
              <input type="search" className="ui-control" aria-label={t('admin:ops.search')} placeholder={t('admin:ops.search')} value={query} onChange={(e) => setQuery(e.target.value)} />
              <select className="ui-control is-filter" aria-label={t('admin:ops.colRole')} value={role} onChange={(e) => setRole(e.target.value)}>
                <option value="">{t('admin:ops.allRoles')}</option>
                {ROLES.map((r) => (
                  <option key={r} value={r}>{t(ROLE_NAME[r])}</option>
                ))}
              </select>
            </div>
            <DataTable columns={columns} rows={shown} caption={t('admin:ops.title')} empty={<EmptyState title={t('admin:ops.emptyNoMatch')} />} />
          </Card>
          {current ? (
            <Inspector
              key={`${current.id}:${current.updated_at}`}
              operator={current}
              self={current.username === me}
              lastAdmin={isLastAdmin(current)}
              labels={data.labels}
              instances={data.instances}
              onAsk={ask}
              onChanged={reload}
              onTemporary={setTemporary}
              onClose={() => setSelected(null)}
            />
          ) : null}
        </div>
      ) : null}
      {creating ? (
        <CreateOperator
          labels={data.labels}
          instances={data.instances}
          onClose={() => setCreating(false)}
          onCreated={(result) => {
            setCreating(false)
            setTemporary({ username: result?.operator?.username ?? '', password: result?.temporary_password ?? '' })
            reload()
          }}
        />
      ) : null}
      <StepUpDialog open={asking !== null} title={asking?.title} onConfirm={asking?.run} onDone={finished} onError={failed} onClose={() => setAsking(null)}>
        {asking?.about}
      </StepUpDialog>
      <Dialog
        open={temporary !== null}
        title={t('admin:opc.password')}
        onClose={() => setTemporary(null)}
        actions={
          <button type="button" className="btn" onClick={() => setTemporary(null)}>
            {t('common:close')}
          </button>
        }
      >
        {temporary ? (
          <div className="temporary">
            <span className="mono">{temporary.username}</span>
            <code className="secret mono" data-testid="temporary-password">{temporary.password}</code>
            <p className="ui-help">{t('admin:opc.passwordHint')}</p>
          </div>
        ) : null}
      </Dialog>
    </>
  )
}

/** One operator: what can be read and changed of them, with the guards the server applies. */
function Inspector({ operator: o, self, lastAdmin, labels, instances, onAsk, onChanged, onTemporary, onClose }) {
  const { t, i18n } = useTranslation()
  const [role, setRole] = useState(o.role)
  const [scope, setScope] = useState(o.scope?.kind ? o.scope : EMPTY_SCOPE)
  const path = `/operators/${o.id}`
  const about = (
    <p className="admin-about">
      <b>{o.display_name}</b> <span className="mono">{o.username}</span>
    </p>
  )
  const roleBlocked = lastAdmin && role !== 'console_admin'
  const scopeChanged = !o.scope || !sameScope(o.scope, scope)
  const write = (title, run, done) => onAsk({ title, about, run, done })
  const disable = o.state === 'active'
  const disableGuard = disable ? (self ? 'admin:ops.selfDisable' : lastAdmin ? 'admin:ops.lastAdmin' : null) : null

  return (
    <Card
      title={o.display_name}
      aside={
        <button type="button" className="iconbtn" aria-label={t('common:close')} onClick={onClose}>
          <Icon name="x" />
        </button>
      }
      className="card inspector"
      aria-label={o.display_name}
    >
      <dl className="kv">
        <dt>{t('admin:ops.colUsername')}</dt>
        <dd className="mono">{o.username}</dd>
        {o.email ? (
          <>
            <dt>{t('admin:opc.email')}</dt>
            <dd>{o.email}</dd>
          </>
        ) : null}
        <dt>{t('admin:ops.col2fa')}</dt>
        <dd>{o.second_factor_enrolled ? t('admin:ops.2faOn') : t('admin:ops.2faPending')}</dd>
        <dt>{t('admin:ops.colState')}</dt>
        <dd>{o.state === 'disabled' ? t('admin:ops.disabled') : o.locked ? t('admin:ops.locked') : t('admin:ops.active')}</dd>
        <dt>{t('admin:ops.colLast')}</dt>
        <dd>{o.last_sign_in_at ? formatWhen(o.last_sign_in_at, i18n.resolvedLanguage) : t('admin:ops.never')}</dd>
      </dl>

      <div className="inspector-edit">
        <Field label={t('admin:opc.role')} error={roleBlocked ? t('admin:ops.lastAdmin') : null}>
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            {ROLES.map((r) => (
              <option key={r} value={r}>{t(ROLE_NAME[r])}</option>
            ))}
          </select>
        </Field>
        <div>
          <button
            type="button"
            className="btn sm"
            disabled={role === o.role || roleBlocked}
            onClick={() => write(t('admin:ops.colRole'), (code) => api.patch(path, { role }, { ...quiet, freshCode: code }))}
          >
            {t('admin:set.save')}
          </button>
        </div>
      </div>

      {o.role !== 'console_admin' ? (
        <div className="inspector-edit">
          <ScopeEditor role={o.role} value={scope} onChange={setScope} labels={labels} instances={instances} error={scopeIsEmpty(scope) ? t('admin:opc.scopeEmpty') : null} />
          <div>
            <button
              type="button"
              className="btn sm"
              disabled={!scopeChanged || scopeIsEmpty(scope)}
              onClick={() => write(t('admin:opc.scope'), (code) => api.put(`${path}/scope`, { kind: scope.kind, values: scope.kind === 'all' ? [] : scope.values }, { ...quiet, freshCode: code }))}
            >
              {t('admin:set.save')}
            </button>
          </div>
        </div>
      ) : null}

      <div className="inspector-acts">
        <button type="button" className="btn sm" onClick={() => write(t('admin:ops.resetPassword'), (code) => api.post(`${path}/reset-password`, undefined, { ...quiet, freshCode: code }), (r) => onTemporary({ username: o.username, password: r?.temporary_password ?? '' }))}>
          <Icon name="key" />
          {t('admin:ops.resetPassword')}
        </button>
        <button type="button" className="btn sm" onClick={() => write(t('admin:ops.reset2fa'), (code) => api.post(`${path}/reset-second-factor`, undefined, { ...quiet, freshCode: code }))}>
          <Icon name="shield" />
          {t('admin:ops.reset2fa')}
        </button>
        {o.locked ? (
          // the server lifts a lock without a code: an account name locked by failures is no new right
          <button type="button" className="btn sm" onClick={() => api.post(`${path}/unlock`, undefined, quiet).then(onChanged, onChanged)}>
            <Icon name="refresh" />
            {t('admin:ops.unlock')}
          </button>
        ) : null}
        <button type="button" className="btn sm" onClick={() => write(t('admin:ops.signOutAll'), (code) => api.delete(`${path}/sessions`, { ...quiet, freshCode: code }))}>
          <Icon name="out" />
          {t('admin:ops.signOutAll')}
        </button>
        <button
          type="button"
          className="btn sm"
          disabled={disableGuard !== null}
          onClick={() => write(disable ? t('admin:ops.disable') : t('admin:ops.enable'), (code) => api.patch(path, { state: disable ? 'disabled' : 'active' }, { ...quiet, freshCode: code }))}
        >
          <Icon name={disable ? 'minus' : 'check'} />
          {disable ? t('admin:ops.disable') : t('admin:ops.enable')}
        </button>
      </div>
      {disableGuard ? <p className="ui-help admin-guard">{t(disableGuard)}</p> : null}
    </Card>
  )
}

/** Creation: identity, role, scope, and the code; the temporary password comes back once, to the caller. */
function CreateOperator({ labels, instances, onClose, onCreated }) {
  const { t } = useTranslation()
  const [form, setForm] = useState({ username: '', display_name: '', email: '', role: 'fleet_viewer' })
  const [scope, setScope] = useState(EMPTY_SCOPE)
  const [errors, setErrors] = useState({})
  const set = (field) => (e) => setForm((f) => ({ ...f, [field]: e.target.value }))
  const fleetRole = form.role !== 'console_admin'

  const confirm = (code) => {
    if (fleetRole && scopeIsEmpty(scope)) {
      setErrors({ scope: t('admin:opc.scopeEmpty') })
      return Promise.reject(NOT_SENT)
    }
    setErrors({})
    const body = { username: form.username.trim(), display_name: form.display_name.trim() || undefined, email: form.email.trim(), role: form.role }
    if (fleetRole) body.scope = { kind: scope.kind, values: scope.kind === 'all' ? [] : scope.values }
    return api.post('/operators', body, { ...quiet, freshCode: code })
  }
  const refused = (error) => {
    if (error === NOT_SENT) return
    if (error?.code === 'username_taken' || error?.code === 'invalid_operator') return setErrors({ username: refusalText(t, error) })
    if (error?.code === 'scope_empty' || error?.code === 'invalid_scope') return setErrors({ scope: refusalText(t, error) })
    setErrors({ form: refusalText(t, error) })
  }

  return (
    <StepUpDialog open title={t('admin:opc.title')} confirmLabel={t('admin:opc.submit')} onConfirm={confirm} onDone={onCreated} onError={refused} onClose={onClose}>
      <div className="create-form">
        {errors.form ? <p className="ui-notice is-bad" role="alert">{errors.form}</p> : null}
        <Field label={t('admin:opc.username')} error={errors.username || null} required>
          <input name="username" autoComplete="off" autoCapitalize="off" spellCheck={false} value={form.username} onChange={set('username')} />
        </Field>
        <Field label={t('admin:opc.displayName')}>
          <input name="display-name" autoComplete="off" value={form.display_name} onChange={set('display_name')} />
        </Field>
        <Field label={t('admin:opc.email')} hint={t('admin:opc.emailHint')}>
          <input name="email" type="email" autoComplete="off" value={form.email} onChange={set('email')} />
        </Field>
        <fieldset className="radio-cards">
          <legend className="ui-label">{t('admin:opc.role')}</legend>
          {ROLES.map((r) => (
            <label key={r} className={`radio-card${form.role === r ? ' on' : ''}`}>
              <input type="radio" name="role" value={r} checked={form.role === r} onChange={set('role')} />
              <span>
                <b>{t(ROLE_NAME[r])}</b>
                <small>{t(ROLE_DESC[r])}</small>
              </span>
            </label>
          ))}
        </fieldset>
        <ScopeEditor role={form.role} value={scope} onChange={setScope} labels={labels} instances={instances} error={errors.scope || null} />
      </div>
    </StepUpDialog>
  )
}

registerSection({ id: 'operators', order: 10, title: 'admin:admin.operators', text: 'admin:admin.operatorsText', Component: Operators })
