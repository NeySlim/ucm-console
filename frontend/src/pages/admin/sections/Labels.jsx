import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../../api/client.js'
import Card from '../../../components/Card.jsx'
import DataTable from '../../../components/DataTable.jsx'
import EmptyState from '../../../components/EmptyState.jsx'
import Field from '../../../components/Field.jsx'
import Icon from '../../../components/Icon.jsx'
import StepUpDialog from '../../../components/StepUpDialog.jsx'
import AdminHeader from '../parts/AdminHeader.jsx'
import { refusalText } from '../parts/refusals.js'
import { registerSection } from './registry.js'

const quiet = { scope: false }
const pathOf = (name) => `/labels/${encodeURIComponent(name)}`

/** Operators whose scope names `label`: the reason a label cannot be deleted, counted as the server counts. */
const scopedBy = (operators, label) => operators.filter((o) => o.scope?.kind === 'labels' && o.scope.values.includes(label)).length

function useLabels() {
  const [data, setData] = useState({ status: 'loading', labels: [], operators: [] })
  const load = useCallback(
    () =>
      Promise.all([api.get('/labels', quiet), api.get('/operators', quiet)]).then(
        ([labels, operators]) => setData({ status: 'ready', labels: labels?.labels || [], operators: Array.isArray(operators) ? operators : [] }),
        () => setData((d) => ({ ...d, status: 'error' })),
      ),
    [],
  )
  useEffect(() => {
    load()
  }, [load])
  return [data, load]
}

/** Labels: how many instances carry each and how many operators it scopes; rename, and delete when unused. */
export default function Labels() {
  const { t } = useTranslation()
  const [data, reload] = useLabels()
  const [renaming, setRenaming] = useState(null)
  const [deleting, setDeleting] = useState(null)
  const [newName, setNewName] = useState('')
  const [notice, setNotice] = useState(null)

  // said before the code: the server refuses an existing name, and a name some scopes hold widens them
  const target = newName.trim().toLowerCase()
  const renamed = renaming !== null && target !== '' && target !== renaming
  const taken = renamed && data.labels.some((l) => l.name === target)
  const widened = renamed && !taken
    ? data.operators.filter((o) => o.scope?.kind === 'labels' && o.scope.values.includes(target) && !o.scope.values.includes(renaming)).map((o) => o.username)
    : []

  const inUse = (name, count) => setNotice({ bad: true, text: t('admin:labels.deleteInUse', { count }), label: name })
  const askDelete = (label) => {
    setNotice(null)
    const count = scopedBy(data.operators, label.name)
    // said before sending: the server refuses a label that a scope or an objective uses
    if (count > 0 || label.in_use) return inUse(label.name, count)
    setDeleting(label.name)
  }
  const failed = (error, name) => {
    if (error?.code === 'label_in_use') inUse(name, scopedBy(data.operators, name))
    else setNotice({ bad: true, text: refusalText(t, error) })
    reload()
  }

  const columns = [
    { key: 'name', label: t('admin:labels.colLabel'), render: (l) => <span className="chip"><b>{l.name}</b></span> },
    { key: 'instances', label: t('admin:labels.colInstances'), className: 'num', render: (l) => l.instance_count },
    { key: 'operators', label: t('admin:labels.colOperators'), className: 'num', render: (l) => scopedBy(data.operators, l.name) },
    {
      key: 'acts',
      label: <span className="sr-only">{t('admin:labels.colLabel')}</span>,
      cardLabel: '',
      className: 'rg',
      render: (l) => (
        <span className="row-acts">
          <button
            type="button"
            className="btn sm"
            aria-label={`${t('admin:labels.rename')} ${l.name}`}
            onClick={() => {
              setNotice(null)
              setNewName(l.name)
              setRenaming(l.name)
            }}
          >
            {t('admin:labels.rename')}
          </button>
          <button type="button" className="btn sm" aria-label={`${t('admin:labels.delete')} ${l.name}`} onClick={() => askDelete(l)}>
            <Icon name="x" />
            {t('admin:labels.delete')}
          </button>
        </span>
      ),
    },
  ]

  return (
    <>
      <AdminHeader counts={data.status === 'ready' ? { labels: data.labels.length, operators: data.operators.length } : { labels: null, operators: null }} />
      {notice ? (
        <p className={`ui-notice${notice.bad ? ' is-bad' : ' is-good'}`} role={notice.bad ? 'alert' : 'status'}>
          {notice.text}
        </p>
      ) : null}
      {data.status === 'loading' ? <EmptyState>{t('common:loading')}</EmptyState> : null}
      {data.status === 'error' ? <EmptyState role="alert">{t('common:loadError')}</EmptyState> : null}
      {data.status === 'ready' ? (
        <Card title={t('admin:labels.title')} aside={data.labels.length} flush>
          <DataTable columns={columns} rows={data.labels} rowKey={(l) => l.name} caption={t('admin:labels.title')} />
        </Card>
      ) : null}
      <StepUpDialog
        open={renaming !== null}
        title={t('admin:labels.rename')}
        confirmLabel={t('admin:labels.rename')}
        disabled={taken}
        onConfirm={(code) => api.patch(pathOf(renaming), { name: newName.trim() }, { ...quiet, freshCode: code })}
        onDone={() => {
          setRenaming(null)
          reload()
        }}
        onError={(error) => {
          setRenaming(null)
          failed(error, renaming)
        }}
        onClose={() => setRenaming(null)}
      >
        <Field label={t('admin:labels.colLabel')} error={taken ? t('admin:labels.renameTaken', { name: target }) : null}>
          <input name="label" className="ui-control mono" autoComplete="off" autoCapitalize="off" spellCheck={false} value={newName} onChange={(e) => setNewName(e.target.value)} />
        </Field>
        {widened.length ? (
          <p className="ui-notice is-warn" role="status">
            {t('admin:labels.renameWidens', { name: target, label: renaming, operators: widened.join(', ') })}
          </p>
        ) : null}
      </StepUpDialog>
      <StepUpDialog
        open={deleting !== null}
        title={t('admin:labels.delete')}
        confirmLabel={t('admin:labels.delete')}
        onConfirm={(code) => api.delete(pathOf(deleting), { ...quiet, freshCode: code })}
        onDone={() => {
          setDeleting(null)
          reload()
        }}
        onError={(error) => {
          setDeleting(null)
          failed(error, deleting)
        }}
        onClose={() => setDeleting(null)}
      >
        <p>
          <span className="chip">
            <b>{deleting}</b>
          </span>
        </p>
      </StepUpDialog>
    </>
  )
}

registerSection({ id: 'labels', order: 30, title: 'admin:admin.labels', text: 'admin:admin.labelsText', Component: Labels })
