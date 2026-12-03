import { useCallback, useEffect, useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../../api/client.js'
import Card from '../../../components/Card.jsx'
import DataTable from '../../../components/DataTable.jsx'
import EmptyState from '../../../components/EmptyState.jsx'
import Icon from '../../../components/Icon.jsx'
import StepUpDialog from '../../../components/StepUpDialog.jsx'
import AdminHeader from '../parts/AdminHeader.jsx'
import { refusalText } from '../parts/refusals.js'
import { OBJECTIVES, registerSection } from './registry.js'
import '../../../styles/views.css'

const quiet = { scope: false }
const MAX_HOURS = 87600
const LABEL = /^[a-z0-9._-]{1,64}(:[a-z0-9._-]{1,64})?$/

const durationText = (t, hours) => (hours < 48 || hours % 24 ? t('admin:objectives.hours', { n: hours }) : t('admin:objectives.days', { n: hours / 24 }))
const asHours = (text) => (/^\d+$/.test(String(text).trim()) ? Number(String(text).trim()) : NaN)
const validHours = (text) => Number.isInteger(asHours(text)) && asHours(text) >= 1 && asHours(text) <= MAX_HOURS
const toDraft = (table) => ({
  defaultHours: String(table.default_hours),
  rows: table.objectives.map((o, i) => ({ id: `s${i}`, label: o.label, hours: String(o.backup_max_age_hours), added: false })),
})

/** The table a PUT sends, or null while a row is not valid (empty, malformed or repeated label, hours out of range). */
function bodyOf(draft) {
  const labels = draft.rows.map((r) => r.label.trim().toLowerCase())
  const valid =
    validHours(draft.defaultHours) &&
    draft.rows.every((r, i) => LABEL.test(labels[i]) && validHours(r.hours)) &&
    new Set(labels).size === labels.length
  if (!valid) return null
  return { default_hours: asHours(draft.defaultHours), objectives: draft.rows.map((r, i) => ({ label: labels[i], backup_max_age_hours: asHours(r.hours) })) }
}

function useObjectives() {
  const [data, setData] = useState({ status: 'loading' })
  const load = useCallback(
    () =>
      Promise.all([api.get('/objectives', quiet), api.get('/labels', quiet)]).then(
        ([table, labels]) => setData({ status: 'ready', table, labels: (labels?.labels || []).map((l) => l.name) }),
        () => setData({ status: 'error' }),
      ),
    [],
  )
  useEffect(() => {
    load()
  }, [load])
  return [data, load]
}

/**
 * Backup objectives: one per label and a default. Every change is a draft until Save, which first asks the server
 * how many instances would change verdict, then sends the whole table with a fresh code.
 */
export default function Objectives() {
  const { t } = useTranslation()
  const [data, reload] = useObjectives()
  const [edited, setEdited] = useState(null)
  const [preview, setPreview] = useState(null)
  const [notice, setNotice] = useState(null)
  const [next, setNext] = useState(0)
  const listId = useId()

  const draft = edited ?? (data.status === 'ready' ? toDraft(data.table) : null)
  const body = draft ? bodyOf(draft) : null
  const saved = data.status === 'ready' ? JSON.stringify(bodyOf(toDraft(data.table))) : null
  const changed = body !== null && JSON.stringify(body) !== saved

  const edit = (fn) => {
    setNotice(null)
    setEdited(fn(draft))
  }
  const setRow = (id, patch) => edit((d) => ({ ...d, rows: d.rows.map((r) => (r.id === id ? { ...r, ...patch } : r)) }))
  const refused = (error) => setNotice(error?.code === 'invalid_objectives' ? t('admin:objectives.invalid') : refusalText(t, error))

  const save = () => {
    if (!changed) return
    setNotice(null)
    api.post('/objectives/preview', body, quiet).then(setPreview, refused)
  }

  const hoursCell = (value, onChange, name) => (
    <span className="obj-hours">
      <input
        type="number"
        min="1"
        max={MAX_HOURS}
        step="1"
        className="ui-control num"
        aria-label={`${t('admin:objectives.colAge')}: ${name}`}
        aria-invalid={validHours(value) ? undefined : true}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
      <span className="muted">{validHours(value) ? durationText(t, asHours(value)) : ''}</span>
    </span>
  )

  const rows = draft ? [...draft.rows, { id: 'default' }] : []
  const columns = [
    {
      key: 'label',
      label: t('admin:objectives.colLabel'),
      render: (r) =>
        r.id === 'default' ? (
          <span className="muted">{t('admin:objectives.default')}</span>
        ) : r.added ? (
          <input
            className="ui-control mono"
            list={listId}
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
            aria-label={t('admin:objectives.colLabel')}
            value={r.label}
            onChange={(e) => setRow(r.id, { label: e.target.value })}
          />
        ) : (
          <span className="chip">
            <b>{r.label}</b>
          </span>
        ),
    },
    {
      key: 'hours',
      label: t('admin:objectives.colAge'),
      render: (r) =>
        r.id === 'default'
          ? hoursCell(draft.defaultHours, (v) => edit((d) => ({ ...d, defaultHours: v })), t('admin:objectives.default'))
          : hoursCell(r.hours, (v) => setRow(r.id, { hours: v }), r.label || t('admin:objectives.colLabel')),
    },
    {
      key: 'acts',
      label: <span className="sr-only">{t('admin:objectives.remove')}</span>,
      cardLabel: '',
      className: 'rg',
      render: (r) =>
        r.id === 'default' ? null : (
          <button
            type="button"
            className="btn sm"
            aria-label={`${t('admin:objectives.remove')} ${r.label}`.trim()}
            onClick={() => edit((d) => ({ ...d, rows: d.rows.filter((x) => x.id !== r.id) }))}
          >
            <Icon name="x" />
            {t('admin:objectives.remove')}
          </button>
        ),
    },
  ]

  return (
    <>
      <AdminHeader
        actions={
          <button type="button" className="btn pri" disabled={!changed} onClick={save}>
            <Icon name="check" />
            {t('admin:objectives.save')}
          </button>
        }
      />
      {notice ? (
        <p className="ui-notice is-bad" role="alert">
          {notice}
        </p>
      ) : null}
      {data.status === 'loading' ? <EmptyState>{t('common:loading')}</EmptyState> : null}
      {data.status === 'error' ? <EmptyState role="alert">{t('common:loadError')}</EmptyState> : null}
      {draft ? (
        <Card title={t('admin:objectives.title')} flush>
          <div className="body">
            <p className="muted">{t('admin:objectives.lead')}</p>
          </div>
          <DataTable columns={columns} rows={rows} rowKey={(r) => r.id} caption={t('admin:objectives.title')} />
          <div className="body">
            <button
              type="button"
              className="btn"
              onClick={() => {
                edit((d) => ({ ...d, rows: [...d.rows, { id: `n${next}`, label: '', hours: '24', added: true }] }))
                setNext((n) => n + 1)
              }}
            >
              <Icon name="plus" />
              {t('admin:objectives.add')}
            </button>
            {body === null ? (
              <p className="ui-notice is-warn" role="status">
                {t('admin:objectives.invalid')}
              </p>
            ) : null}
          </div>
          <datalist id={listId}>
            {data.labels.map((l) => (
              <option key={l} value={l} />
            ))}
          </datalist>
        </Card>
      ) : null}
      <StepUpDialog
        open={preview !== null}
        title={t('admin:objectives.title')}
        confirmLabel={t('admin:objectives.save')}
        onConfirm={(code) => api.put('/objectives', body, { ...quiet, freshCode: code })}
        onDone={() => {
          setPreview(null)
          setEdited(null)
          reload()
        }}
        onError={(error) => {
          setPreview(null)
          refused(error)
        }}
        onClose={() => setPreview(null)}
      >
        {preview ? (
          <div className="obj-concerned" role="status">
            <b>{t('admin:objectives.concerned')}</b> <span className="num" data-count={preview.count}>{preview.count}</span>
            {preview.instances?.length ? (
              <div className="chips">
                {preview.instances.map((i) => (
                  <span key={i.instance_id} className="chip">
                    <b>{i.name}</b>
                  </span>
                ))}
              </div>
            ) : null}
          </div>
        ) : null}
      </StepUpDialog>
    </>
  )
}

registerSection({ ...OBJECTIVES, Component: Objectives })
