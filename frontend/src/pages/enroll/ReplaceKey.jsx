import { useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import Dialog from '../../components/Dialog.jsx'
import Icon from '../../components/Icon.jsx'
import { useToast } from '../../components/Toast.jsx'
import Diagnostic from './Diagnostic.jsx'
import { codeRefusal, isBlocking, issueOf } from './diagnostics.js'
import { useConsoleAddress } from './format.js'
import { Checks, CodeField, KeyField } from './parts.jsx'
import '../../styles/auth.css'
import '../../styles/enroll.css'

/**
 * Paste the key of an instance again (after a change of address or trust, or a new key): it goes only through
 * the trust already confirmed. A changed certificate or identity offers its review.
 */
export default function ReplaceKey({ open, ...rest }) {
  return open ? <Replace {...rest} /> : null
}

function Replace({ instance, onClose, onSaved, onReviewCertificate, onReviewIdentity }) {
  const { t } = useTranslation()
  const toast = useToast()
  const address = useConsoleAddress()
  const formId = useId()
  const [key, setKey] = useState('')
  const [code, setCode] = useState('')
  const [errors, setErrors] = useState({})
  const [issue, setIssue] = useState(null)
  const [busy, setBusy] = useState(false)
  const [saved, setSaved] = useState(null)

  const submit = async (e) => {
    e.preventDefault()
    if (busy || saved) return
    const found = {}
    if (!key) found.key = 'enroll:add.keyMissing'
    else if (!key.startsWith('ucm_ak_')) found.key = 'enroll:add.keyFormat'
    if (!code.trim()) found.code = 'auth:totp.codeMissing'
    setErrors(found)
    if (found.key || found.code) return
    setBusy(true)
    setIssue(null)
    try {
      const data = await api.put(`/instances/${instance.id}/key`, { api_key: key }, { scope: false, freshCode: code.trim() })
      setKey('')
      setSaved(data)
      toast({ text: t('enroll:key.saved', { name: instance.name }) })
      onSaved?.(data)
    } catch (failure) {
      const refused = codeRefusal(failure)
      if (refused) return setErrors({ code: refused })
      const found2 = issueOf(failure, { address, url: instance.url, since: new Date().toLocaleTimeString() })
      if (found2.field) setErrors({ [found2.field]: found2.message })
      else setIssue(found2)
    } finally {
      setCode('')
      setBusy(false)
    }
  }

  const review = issue?.code === 'tlsMismatch' && onReviewCertificate
    ? () => onReviewCertificate()
    : issue?.code === 'identity' && onReviewIdentity
      ? () => onReviewIdentity(issue.ids?.reported)
      : undefined
  const actions = saved ? (
    <button type="button" className="btn pri" onClick={() => onClose?.()}>
      <Icon name="check" />
      {t('enroll:add.close')}
    </button>
  ) : (
    <>
      <button type="button" className="btn" onClick={() => onClose?.()} disabled={busy}>{t('enroll:add.cancel')}</button>
      <button type="submit" form={formId} className="btn pri" disabled={busy || isBlocking(issue)}>
        <Icon name="key" />
        {t('enroll:edit.save')}
      </button>
    </>
  )

  return (
    <Dialog open title={t('enroll:key.title', { name: instance.name })} onClose={busy ? undefined : onClose} actions={actions}>
      <form id={formId} className="box-form" noValidate onSubmit={submit}>
        <Diagnostic issue={issue} onReview={review} />
        {saved ? (
          <>
            <p className="add-lead">{t('enroll:add.checksLead')}</p>
            <Checks instance={saved} warnings={saved.warnings} address={address} />
          </>
        ) : (
          <>
            <p className="ui-notice">
              <Icon name="info" />
              <span>{address ? t('enroll:add.howTo', { address }) : t('enroll:add.howToNoAddress')}</span>
            </p>
            <KeyField value={key} onChange={(v) => { setKey(v); setErrors((x) => ({ ...x, key: null })); setIssue(null) }} error={errors.key} />
            <CodeField value={code} onChange={(v) => { setCode(v); setErrors((x) => ({ ...x, code: null })) }} error={errors.code} />
          </>
        )}
      </form>
    </Dialog>
  )
}
