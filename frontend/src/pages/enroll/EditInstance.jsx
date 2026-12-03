import { useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import Dialog from '../../components/Dialog.jsx'
import Field from '../../components/Field.jsx'
import Icon from '../../components/Icon.jsx'
import StepUpDialog from '../../components/StepUpDialog.jsx'
import { useToast } from '../../components/Toast.jsx'
import Diagnostic from './Diagnostic.jsx'
import { isBlocking, issueOf } from './diagnostics.js'
import { isHttps, parseLabels } from './format.js'
import { CertificateView, ConfirmFingerprint, TrustChoice } from './parts.jsx'
import '../../styles/auth.css'
import '../../styles/enroll.css'

/**
 * Edit an instance: name and labels; a new address or trust mode goes through the certificate again and erases
 * the stored key. Every save is confirmed by a fresh code. `onSaved(instance)`; `instance.key_erased` asks for the key.
 */
export default function EditInstance({ open, ...rest }) {
  return open ? <Edit {...rest} /> : null
}

const sameList = (a, b) => a.length === b.length && a.every((x, i) => x === b[i])

function Edit({ instance, onClose, onSaved }) {
  const { t } = useTranslation()
  const toast = useToast()
  const formId = useId()
  const [name, setName] = useState(instance.name)
  const [url, setUrl] = useState(instance.url)
  const [labels, setLabels] = useState((instance.labels || []).join(', '))
  const [probe, setProbe] = useState(null)
  const [trust, setTrust] = useState(instance.trust_mode || 'pin')
  const [caPem, setCaPem] = useState(instance.ca_pem || '')
  const [confirmed, setConfirmed] = useState(false)
  const [errors, setErrors] = useState({})
  const [issue, setIssue] = useState(null)
  const [busy, setBusy] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [retrust, setRetrust] = useState(false)

  const moved = url.trim() !== instance.url
  // a new address or a new trust mode: both are confirmed on the certificate presented now
  const reaching = moved || retrust
  // only a trust that is sent is confirmed on the fingerprint: the same pin mode sends none
  const sendsTrust = moved || (retrust && (trust !== instance.trust_mode || trust === 'ca'))

  const changes = () => {
    const body = {}
    if (name.trim() && name.trim() !== instance.name) body.name = name.trim()
    const next = [...parseLabels(labels).labels].sort()
    if (!sameList(next, [...(instance.labels || [])].sort())) body.labels = next
    if (moved) body.url = probe.url
    if (sendsTrust) {
      body.trust = trust === 'ca' ? { mode: 'ca', ca_pem: caPem } : { mode: trust }
      body.fingerprint = probe.certificate.fingerprint
    }
    return body
  }

  const save = async (e) => {
    e.preventDefault()
    if (busy) return
    const found = {}
    if (!url.trim()) found.url = 'enroll:add.urlMissing'
    else if (!isHttps(url)) found.url = 'enroll:add.urlHttps'
    if (parseLabels(labels).invalid) found.labels = 'enroll:add.labelsInvalid'
    if (probe && sendsTrust) {
      if (!confirmed) found.confirm = 'enroll:add.confirmMissing'
      if (trust === 'ca' && !caPem.trim()) found.caPem = 'enroll:add.caInvalid'
    }
    setErrors(found)
    if (Object.values(found).some(Boolean)) return
    setIssue(null)
    if (reaching && !probe) {
      // the certificate is shown first: nothing is saved before it is confirmed
      setBusy(true)
      try {
        const data = await api.post('/instances/probe', { url: url.trim() }, { scope: false })
        setProbe(data)
        setConfirmed(false)
        if (trust === 'system' && !data?.certificate?.trusted_by_system) setTrust('pin')
      } catch (error) {
        const found2 = issueOf(error, { url: url.trim() })
        if (found2.field) setErrors({ [found2.field]: found2.message })
        else setIssue(found2)
      } finally {
        setBusy(false)
      }
      return
    }
    if (!Object.keys(changes()).length) return onClose?.()
    setConfirming(true)
  }

  const keepTrust = () => {
    setRetrust(false)
    setProbe(null)
    setConfirmed(false)
    setTrust(instance.trust_mode || 'pin')
    setCaPem(instance.ca_pem || '')
    setIssue(null)
    setErrors((x) => ({ ...x, confirm: null, caPem: null }))
  }

  const changeUrl = (value) => {
    setUrl(value)
    setProbe(null)
    setConfirmed(false)
    setIssue(null)
    setErrors((x) => ({ ...x, url: null }))
  }

  if (confirming) {
    return (
      <StepUpDialog
        open
        confirmLabel={t('enroll:edit.save')}
        onConfirm={(code) => api.patch(`/instances/${instance.id}`, changes(), { scope: false, freshCode: code })}
        onDone={(data) => {
          toast({ text: t('enroll:edit.saved', { name: data?.name ?? instance.name }) })
          // closed first: what onSaved opens next (the key to paste again) stays open
          onClose?.()
          onSaved?.(data)
        }}
        onError={(error) => {
          setConfirming(false)
          const found2 = issueOf(error, { url: url.trim() })
          if (found2.certificate) {
            setProbe((p) => ({ ...p, certificate: found2.certificate }))
            setConfirmed(false)
          }
          if (found2.field) setErrors({ [found2.field]: found2.message })
          else setIssue(found2)
        }}
        onClose={() => setConfirming(false)}
      />
    )
  }

  return (
    <Dialog
      open
      title={t('enroll:edit.title', { name: instance.name })}
      onClose={busy ? undefined : onClose}
      actions={
        <>
          <button type="button" className="btn" onClick={() => onClose?.()} disabled={busy}>{t('enroll:add.cancel')}</button>
          <button type="submit" form={formId} className="btn pri" disabled={busy || isBlocking(issue) || (sendsTrust && probe && !confirmed)}>
            <Icon name={reaching && !probe ? 'right' : 'check'} />
            {t(reaching && !probe ? (busy ? 'enroll:add.connecting' : 'enroll:add.connect') : 'enroll:edit.save')}
          </button>
        </>
      }
    >
      <form id={formId} className="box-form add-wizard" noValidate onSubmit={save}>
        <Diagnostic issue={issue} />
        <Field label={t('enroll:add.name')} hint={t('enroll:add.nameHint')}>
          <input name="name" type="text" className="ui-control" autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label={t('enroll:add.url')} error={errors.url ? t(errors.url) : null}>
          <input name="url" type="url" className="ui-control mono" autoComplete="off" spellCheck={false} autoCapitalize="off" aria-invalid={issue ? true : undefined} value={url} onChange={(e) => changeUrl(e.target.value)} />
        </Field>
        {!reaching ? (
          <p>
            <button type="button" className="btn sm" onClick={() => setRetrust(true)}>
              {t('enroll:edit.changeTrust')}
            </button>
          </p>
        ) : null}
        {retrust && !moved ? (
          <p>
            <button type="button" className="btn sm" onClick={keepTrust} disabled={busy}>
              {t('enroll:edit.keepTrust')}
            </button>
          </p>
        ) : null}
        {/* once the certificate is shown, the key is erased only if a trust goes with the save */}
        {reaching && (!probe || sendsTrust) ? (
          <p className="ui-notice is-warn" role="status" data-url-change>
            <Icon name="alert" />
            <span>{t('enroll:edit.urlChange')}</span>
          </p>
        ) : null}
        <Field label={t('enroll:add.labels')} hint={t('enroll:add.labelsHint')} error={errors.labels ? t(errors.labels) : null}>
          <input name="labels" type="text" className="ui-control" autoComplete="off" spellCheck={false} autoCapitalize="off" value={labels} onChange={(e) => { setLabels(e.target.value); setErrors((x) => ({ ...x, labels: null })) }} />
        </Field>
        {reaching && probe ? (
          <>
            <p className="add-lead">{t('enroll:add.certLead')}</p>
            <CertificateView certificate={probe.certificate} />
            <TrustChoice
              value={trust}
              onChange={(m) => { setTrust(m); setErrors((x) => ({ ...x, caPem: null })) }}
              systemTrusted={Boolean(probe.certificate?.trusted_by_system)}
              caPem={caPem}
              onCaPem={(v) => { setCaPem(v); setErrors((x) => ({ ...x, caPem: null })) }}
              caError={errors.caPem}
            />
            {sendsTrust ? (
              <ConfirmFingerprint checked={confirmed} onChange={(v) => { setConfirmed(v); setErrors((x) => ({ ...x, confirm: null })) }} error={errors.confirm} />
            ) : null}
          </>
        ) : null}
      </form>
    </Dialog>
  )
}
