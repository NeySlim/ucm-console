import { useId } from 'react'
import { useTranslation } from 'react-i18next'

/**
 * The scope of a fleet role: the whole fleet, instances carrying some labels, or a list of instances.
 * `labels` are names, `instances` are `{ id, name }`; a console administrator gets the note instead.
 */
export default function ScopeEditor({ role, value, onChange, labels, instances, error }) {
  const { t } = useTranslation()
  const name = useId()
  if (role === 'console_admin') return <p className="ui-help">{t('admin:opc.scopeAdminNote')}</p>
  const kinds = [
    ['all', t('admin:opc.scopeAll')],
    ['labels', t('admin:opc.scopeLabels')],
    ['instances', t('admin:opc.scopeList')],
  ]
  const choices = value.kind === 'labels' ? labels.map((l) => [l, l]) : value.kind === 'instances' ? instances.map((i) => [i.id, i.name]) : []
  const toggle = (v) => onChange({ ...value, values: value.values.includes(v) ? value.values.filter((x) => x !== v) : [...value.values, v] })
  return (
    <fieldset className="scope-editor">
      <legend className="ui-label">{t('admin:opc.scope')}</legend>
      <div className="scope-kinds">
        {kinds.map(([kind, label]) => (
          <label key={kind} className="ui-check-line">
            <input type="radio" name={name} value={kind} checked={value.kind === kind} onChange={() => onChange({ kind, values: [] })} />
            {label}
          </label>
        ))}
      </div>
      {choices.length ? (
        <div className="scope-values" role="group" aria-label={value.kind === 'labels' ? t('admin:opc.scopeLabels') : t('admin:opc.scopeList')}>
          {choices.map(([v, label]) => (
            <label key={v} className="ui-check-line">
              <input type="checkbox" checked={value.values.includes(v)} onChange={() => toggle(v)} />
              <span className={value.kind === 'labels' ? 'mono' : undefined}>{label}</span>
            </label>
          ))}
        </div>
      ) : null}
      {error ? <p className="ui-error" role="alert">{error}</p> : null}
    </fieldset>
  )
}
