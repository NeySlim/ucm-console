import { useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import Dialog from '../../components/Dialog.jsx'
import Field from '../../components/Field.jsx'
import Icon from '../../components/Icon.jsx'
import { useToast } from '../../components/Toast.jsx'
import Diagnostic from './Diagnostic.jsx'
import { codeRefusal, issueOf } from './diagnostics.js'
import { CodeField } from './parts.jsx'
import '../../styles/auth.css'
import '../../styles/enroll.css'

/** Remove an instance: its name typed as it is, then a fresh code. `onRemoved(result)` once it is gone. */
export default function RemoveInstance({ open, ...rest }) {
  return open ? <Remove {...rest} /> : null
}

function Remove({ instance, onClose, onRemoved }) {
  const { t } = useTranslation()
  const toast = useToast()
  const formId = useId()
  const [typed, setTyped] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState(null)
  const [issue, setIssue] = useState(null)
  const [busy, setBusy] = useState(false)
  // an instance that did not answer keeps its key: said here until the operator closes the dialog
  const [left, setLeft] = useState(null)

  const ready = typed.trim() === instance.name && code.trim() !== ''

  const submit = async (e) => {
    e.preventDefault()
    if (busy || !ready || left) return
    setBusy(true)
    setError(null)
    setIssue(null)
    try {
      const result = await api.delete(`/instances/${instance.id}`, { scope: false, body: { name: typed.trim() }, freshCode: code.trim() })
      if (result?.revocation === 'unreachable') {
        // the caller hears of the removal when this warning is closed, so it is not taken away before
        setLeft(result)
      } else {
        const key = result?.revocation === 'no_key' ? 'enroll:remove.doneNoKey' : 'enroll:remove.done'
        toast({ text: t(key, { name: instance.name }) })
        onClose?.()
        onRemoved?.(result)
      }
    } catch (failure) {
      const refused = codeRefusal(failure)
      if (refused) setError(refused)
      else setIssue(issueOf(failure, { url: instance.url }))
    } finally {
      setCode('')
      setBusy(false)
    }
  }

  const finish = () => {
    onClose?.()
    onRemoved?.(left)
  }
  const actions = left ? (
    <button type="button" className="btn pri" onClick={finish}>
      <Icon name="check" />
      {t('enroll:add.close')}
    </button>
  ) : (
    <>
      <button type="button" className="btn" onClick={() => onClose?.()} disabled={busy}>{t('enroll:add.cancel')}</button>
      <button type="submit" form={formId} className="btn danger" disabled={busy || !ready}>
        <Icon name="x" />
        {t('enroll:remove.submit')}
      </button>
    </>
  )

  return (
    <Dialog open title={t('enroll:remove.title', { name: instance.name })} onClose={busy ? undefined : left ? finish : onClose} actions={actions}>
      {left ? (
        <p className="ui-notice is-warn" role="alert" data-left-to-revoke>
          <Icon name="alert" />
          <span>{t('enroll:remove.unreachable', { name: instance.name, prefix: left.key_prefix || '' })}</span>
        </p>
      ) : (
        <form id={formId} className="box-form" noValidate onSubmit={submit}>
          <Diagnostic issue={issue} />
          <p className="add-lead">{t('enroll:remove.lead')}</p>
          <Field label={t('enroll:remove.confirmName')}>
            <input name="confirm-name" type="text" className="ui-control" autoComplete="off" spellCheck={false} value={typed} onChange={(e) => setTyped(e.target.value)} />
          </Field>
          <CodeField value={code} onChange={(v) => { setCode(v); setError(null) }} error={error} />
        </form>
      )}
    </Dialog>
  )
}
