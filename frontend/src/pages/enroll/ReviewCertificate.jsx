import { useEffect, useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import Dialog from '../../components/Dialog.jsx'
import EmptyState from '../../components/EmptyState.jsx'
import Icon from '../../components/Icon.jsx'
import { useToast } from '../../components/Toast.jsx'
import Diagnostic from './Diagnostic.jsx'
import { codeRefusal, issueOf } from './diagnostics.js'
import { formatFingerprint } from './format.js'
import { CertificateView, CodeField, ConfirmFingerprint } from './parts.jsx'
import '../../styles/auth.css'
import '../../styles/enroll.css'

// a value the instance does not have is shown as absent, never as an empty string
const ABSENT = '—'

/**
 * Review a changed certificate (tls_mismatch): the confirmed public key and the one presented now side by side,
 * the certificate read again by the console, a confirmation and a fresh code; nothing is trusted without both.
 */
export default function ReviewCertificate({ open, ...rest }) {
  return open ? <Review {...rest} /> : null
}

function Review({ instance, onClose, onTrusted }) {
  const { t } = useTranslation()
  const toast = useToast()
  const formId = useId()
  const [probe, setProbe] = useState(null)
  const [issue, setIssue] = useState(null)
  const [confirmed, setConfirmed] = useState(false)
  const [code, setCode] = useState('')
  const [errors, setErrors] = useState({})
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let live = true
    api.post('/instances/probe', { url: instance.url }, { scope: false }).then(
      (data) => live && setProbe(data),
      (error) => live && setIssue(issueOf(error, { url: instance.url })),
    )
    return () => {
      live = false
    }
  }, [instance.url])

  const submit = async (e) => {
    e.preventDefault()
    if (busy || !probe) return
    const found = {}
    if (!confirmed) found.confirm = 'enroll:add.confirmMissing'
    if (!code.trim()) found.code = 'auth:totp.codeMissing'
    setErrors(found)
    if (found.confirm || found.code) return
    setBusy(true)
    setIssue(null)
    try {
      const data = await api.post(`/instances/${instance.id}/trust`, { fingerprint: probe.certificate.fingerprint }, { scope: false, freshCode: code.trim() })
      toast({ text: t('enroll:tls.trusted', { name: instance.name }) })
      onTrusted?.(data)
      onClose?.()
    } catch (error) {
      const refused = codeRefusal(error)
      if (refused) return setErrors({ code: refused })
      const found2 = issueOf(error, { url: instance.url })
      if (found2.certificate) {
        // changed again while being read: this is the one to compare now
        setProbe((p) => ({ ...p, certificate: found2.certificate }))
        setConfirmed(false)
      }
      if (found2.field) setErrors({ [found2.field]: found2.message })
      else setIssue(found2)
    } finally {
      setCode('')
      setBusy(false)
    }
  }

  const presented = probe?.certificate?.public_key_sha256
  return (
    <Dialog
      open
      title={t('enroll:tls.title', { name: instance.name })}
      onClose={busy ? undefined : onClose}
      actions={
        <>
          <button type="button" className="btn" onClick={() => onClose?.()} disabled={busy}>{t('enroll:add.cancel')}</button>
          <button type="submit" form={formId} className="btn pri" disabled={busy || !probe || !confirmed || !code.trim()}>
            <Icon name="check" />
            {t('enroll:tls.trustNew')}
          </button>
        </>
      }
    >
      <form id={formId} className="box-form add-wizard" noValidate onSubmit={submit}>
        <Diagnostic issue={issue} />
        <dl className="kv pins">
          <dt>{t('enroll:tls.confirmed')}</dt>
          <dd className="mono fp" data-pin="confirmed">{instance.public_key_sha256 ? formatFingerprint(instance.public_key_sha256) : ABSENT}</dd>
          <dt>{t('enroll:tls.presented')}</dt>
          <dd className="mono fp" data-pin="presented">{presented ? formatFingerprint(presented) : ABSENT}</dd>
        </dl>
        {probe ? (
          <>
            <p className="add-lead">{t('enroll:add.certLead')}</p>
            <CertificateView certificate={probe.certificate} />
            <ConfirmFingerprint checked={confirmed} onChange={(v) => { setConfirmed(v); setErrors((x) => ({ ...x, confirm: null })) }} error={errors.confirm} />
            <CodeField lead={t('enroll:tls.stepUp')} value={code} onChange={(v) => { setCode(v); setErrors((x) => ({ ...x, code: null })) }} error={errors.code} />
          </>
        ) : issue ? null : (
          <EmptyState>{t('common:loading')}</EmptyState>
        )}
      </form>
    </Dialog>
  )
}
