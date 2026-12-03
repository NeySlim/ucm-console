import { useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import Dialog from '../../components/Dialog.jsx'
import Icon from '../../components/Icon.jsx'
import { useToast } from '../../components/Toast.jsx'
import Diagnostic from './Diagnostic.jsx'
import { codeRefusal, issueOf } from './diagnostics.js'
import { CodeField } from './parts.jsx'
import '../../styles/auth.css'
import '../../styles/enroll.css'

const ABSENT = '—'

/**
 * Review a changed identity: the known and the reported instance ID, and the new one accepted with a fresh code
 * only if the reinstallation was on purpose; `onRemove` offers the removal instead.
 */
export default function ReviewIdentity({ open, ...rest }) {
  return open ? <Review {...rest} /> : null
}

function Review({ instance, reported, onClose, onAccepted, onRemove }) {
  const { t } = useTranslation()
  const toast = useToast()
  const formId = useId()
  const [code, setCode] = useState('')
  const [error, setError] = useState(null)
  const [issue, setIssue] = useState(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    if (busy || !reported) return
    if (!code.trim()) return setError('auth:totp.codeMissing')
    setBusy(true)
    setIssue(null)
    try {
      const data = await api.post(`/instances/${instance.id}/identity`, { instance_id: reported }, { scope: false, freshCode: code.trim() })
      toast({ text: t('enroll:ident.accepted', { name: instance.name }) })
      onAccepted?.(data)
      onClose?.()
    } catch (failure) {
      const refused = codeRefusal(failure)
      if (refused) setError(refused)
      else setIssue(issueOf(failure, { url: instance.url }))
    } finally {
      setCode('')
      setBusy(false)
    }
  }

  return (
    <Dialog
      open
      title={t('enroll:ident.title', { name: instance.name })}
      onClose={busy ? undefined : onClose}
      actions={
        <>
          {onRemove ? (
            <button type="button" className="btn danger" onClick={onRemove} disabled={busy}>
              <Icon name="x" />
              {t('enroll:remove.submit')}
            </button>
          ) : null}
          <span className="grow" />
          <button type="button" className="btn" onClick={() => onClose?.()} disabled={busy}>{t('enroll:add.cancel')}</button>
          <button type="submit" form={formId} className="btn pri" disabled={busy || !reported || !code.trim()}>
            <Icon name="check" />
            {t('enroll:ident.accept')}
          </button>
        </>
      }
    >
      <form id={formId} className="box-form" noValidate onSubmit={submit}>
        <Diagnostic issue={issue} />
        <dl className="kv pins">
          <dt>{t('enroll:ident.known')}</dt>
          <dd className="mono" data-id="known">{instance.instance_id || ABSENT}</dd>
          <dt>{t('enroll:ident.reported')}</dt>
          <dd className="mono" data-id="reported">{reported || ABSENT}</dd>
        </dl>
        <p className="ui-notice is-warn">
          <Icon name="alert" />
          <span>{t('enroll:ident.acceptHint')}</span>
        </p>
        <CodeField value={code} onChange={(v) => { setCode(v); setError(null) }} error={error} />
      </form>
    </Dialog>
  )
}
