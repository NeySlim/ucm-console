import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../../api/client.js'
import Card from '../../../components/Card.jsx'
import EmptyState from '../../../components/EmptyState.jsx'
import Field from '../../../components/Field.jsx'
import StepUpDialog from '../../../components/StepUpDialog.jsx'
import AdminHeader from '../parts/AdminHeader.jsx'
import { listKeeps } from '../parts/cidr.js'
import { refusalText } from '../parts/refusals.js'
import { registerSection } from './registry.js'

/* global __CONSOLE_VERSION__ */
const VERSION = typeof __CONSOLE_VERSION__ === 'string' ? __CONSOLE_VERSION__ : ''
const quiet = { scope: false }
const NETWORKS = 'access.allowed_networks'
// the settings this page shows, by group; one the server does not define is not rendered
const GROUPS = [
  ['admin:set.access', [
    { key: NETWORKS, type: 'networks', label: 'admin:set.accessList', hint: 'admin:set.accessHint' },
    { key: 'console.address', type: 'address', label: 'admin:set.address', hint: 'admin:set.addressHint' },
  ]],
  ['admin:set.sessions', [
    { key: 'session.idle_minutes', type: 'int', label: 'admin:set.idle', unit: 'admin:set.minutes' },
    { key: 'sign_in.lockout_threshold', type: 'int', label: 'admin:set.lockout' },
  ]],
  ['admin:set.collector', [
    { key: 'collector.period_seconds', type: 'int', label: 'admin:set.interval', unit: 'admin:set.seconds' },
    { key: 'collector.retention_days', type: 'int', label: 'admin:set.retention', unit: 'admin:set.days' },
  ]],
]
const FIELDS = GROUPS.flatMap(([, fields]) => fields)
const KEY_SOURCE = { file: 'admin:set.keyFileOk', env: 'admin:set.keyFileEnv' }

const shown = (field, value) => (field.type === 'networks' ? (Array.isArray(value) ? value.join('\n') : '') : value == null ? '' : String(value))
const lines = (text) => text.split('\n').map((l) => l.trim()).filter(Boolean)
// the spaces around a pasted address are not part of it
const parsed = (field, text) =>
  field.type === 'networks' ? lines(text) : field.type === 'address' ? text.trim() : field.type === 'int' ? (/^-?\d+$/.test(text.trim()) ? Number(text.trim()) : text) : text
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)

function useSettings() {
  const [data, setData] = useState({ status: 'loading' })
  const load = useCallback(
    () =>
      Promise.allSettled([api.get('/settings', quiet), api.get('/settings/about', quiet), api.get('/account/sessions', quiet)]).then(([values, about, sessions]) => {
        if (values.status !== 'fulfilled') return setData({ status: 'error' })
        const here = sessions.status === 'fulfilled' && Array.isArray(sessions.value) ? sessions.value.find((s) => s.current) : null
        setData({
          status: 'ready',
          values: values.value || {},
          keySource: about.status === 'fulfilled' ? (about.value?.key_source ?? null) : undefined,
          address: here?.address || null,
        })
      }),
    [],
  )
  useEffect(() => {
    load()
  }, [load])
  return [data, setData]
}

/** Console settings: each group's fields, then the save bar; Save asks for a fresh code. */
export default function Settings() {
  const { t } = useTranslation()
  const [data, setData] = useSettings()
  const [form, setForm] = useState({})
  const [asking, setAsking] = useState(false)
  const [notice, setNotice] = useState(null)

  const present = data.status === 'ready' ? FIELDS.filter((f) => Object.prototype.hasOwnProperty.call(data.values, f.key)) : []
  const text = (f) => form[f.key] ?? shown(f, data.values[f.key])
  const changes = {}
  for (const f of present) {
    const value = parsed(f, text(f))
    if (!same(value, data.values[f.key])) changes[f.key] = value
  }
  const dirty = Object.keys(changes).length > 0
  const networks = present.some((f) => f.key === NETWORKS) ? lines(text(FIELDS[0])) : []
  // said before sending: the server refuses a list that leaves out the address it sees for this session
  const locksOut = NETWORKS in changes && !listKeeps(data.address, networks)

  const edit = (key) => (e) => {
    setNotice(null)
    setForm((f) => ({ ...f, [key]: e.target.value }))
  }
  const saved = (values) => {
    setAsking(false)
    setForm({})
    setData((d) => ({ ...d, values: values || d.values }))
    setNotice({ text: t('admin:set.saved') })
  }
  const refused = (error) => {
    setAsking(false)
    const text = error?.code === 'would_lock_out' ? t('admin:set.accessSelf', { address: data.address || '' }) : refusalText(t, error)
    setNotice({ bad: true, text })
  }

  return (
    <>
      <AdminHeader />
      {data.status === 'loading' ? <EmptyState>{t('common:loading')}</EmptyState> : null}
      {data.status === 'error' ? <EmptyState role="alert">{t('common:loadError')}</EmptyState> : null}
      {data.status === 'ready' ? (
        <Card title={t('admin:set.title')} flush>
          {GROUPS.map(([title, fields]) => {
            const here = fields.filter((f) => present.includes(f))
            if (!here.length) return null
            return (
              <section key={title} className="set-group">
                <h3>{t(title)}</h3>
                <div className="set-fields">
                  {here.map((f) => (
                    <div key={f.key} className={f.unit ? 'with-unit' : undefined}>
                      <Field label={t(f.label)} hint={f.hint ? t(f.hint) : null} error={f.key === NETWORKS && locksOut ? t('admin:set.accessSelf', { address: data.address }) : null}>
                        {f.type === 'networks' ? (
                          <textarea className="ui-control mono" rows={4} spellCheck={false} value={text(f)} onChange={edit(f.key)} />
                        ) : (
                          <input className="ui-control" inputMode={f.type === 'int' ? 'numeric' : undefined} value={text(f)} onChange={edit(f.key)} />
                        )}
                      </Field>
                      {f.unit ? <span className="muted unit">{t(f.unit)}</span> : null}
                    </div>
                  ))}
                </div>
              </section>
            )
          })}
          <section className="set-group">
            <h3>{t('admin:set.about')}</h3>
            <dl className="kv set-fields">
              <dt>{t('shell:product')}</dt>
              <dd className="mono">{VERSION}</dd>
              {data.keySource !== undefined ? (
                <>
                  <dt>{t('admin:set.keyFile')}</dt>
                  <dd>{t(KEY_SOURCE[data.keySource] || 'admin:set.keyFileNone')}</dd>
                </>
              ) : null}
            </dl>
          </section>
          <div className="settings-savebar">
            {notice ? (
              <span className={notice.bad ? 't-bad' : 't-ok'} role={notice.bad ? 'alert' : 'status'}>
                {notice.text}
              </span>
            ) : !dirty ? (
              <span className="muted">{t('admin:set.noChange')}</span>
            ) : null}
            <span className="acts">
              {dirty ? (
                <button type="button" className="btn" onClick={() => setForm({})}>
                  {t('admin:set.cancelChanges')}
                </button>
              ) : null}
              <button type="button" className="btn pri" disabled={!dirty || locksOut} onClick={() => setAsking(true)}>
                {t('admin:set.save')}
              </button>
            </span>
          </div>
        </Card>
      ) : null}
      <StepUpDialog open={asking} onConfirm={(code) => api.put('/settings', changes, { ...quiet, freshCode: code })} onDone={saved} onError={refused} onClose={() => setAsking(false)} />
    </>
  )
}

registerSection({ id: 'settings', order: 60, title: 'admin:admin.settings', text: 'admin:admin.settingsText', Component: Settings })
