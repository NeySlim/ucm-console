import { useId, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import Dialog from '../../components/Dialog.jsx'
import Field from '../../components/Field.jsx'
import Icon from '../../components/Icon.jsx'
import { useToast } from '../../components/Toast.jsx'
import Diagnostic from './Diagnostic.jsx'
import { codeRefusal, isBlocking, issueOf } from './diagnostics.js'
import { hostOf, isHttps, parseLabels, useConsoleAddress } from './format.js'
import { CertificateView, Checks, CodeField, ConfirmFingerprint, KeyField, TrustChoice } from './parts.jsx'
import '../../styles/auth.css'
import '../../styles/enroll.css'

const STEPS = ['enroll:add.step1', 'enroll:add.step2', 'enroll:add.step3']

/**
 * The add wizard (route /instances/add): address, certificate, key. Mounted while open only, so closing it
 * forgets everything typed, the key first.
 */
export default function AddInstance({ open = true, ...rest }) {
  return open ? <Wizard {...rest} /> : null
}

function Steps({ step }) {
  const { t } = useTranslation()
  return (
    <ol className="add-steps">
      {STEPS.map((label, i) => (
        <li key={label} className={i + 1 === step ? 'on' : i + 1 < step ? 'done' : undefined} aria-current={i + 1 === step ? 'step' : undefined}>
          <span className="n">{i + 1}</span>
          <span>{t(label)}</span>
        </li>
      ))}
    </ol>
  )
}

function Wizard({ onClose, onAdded }) {
  const { t } = useTranslation()
  const toast = useToast()
  const address = useConsoleAddress()
  const formId = useId()
  const [step, setStep] = useState(1)
  const [name, setName] = useState('')
  const [url, setUrl] = useState('')
  const [labels, setLabels] = useState('')
  const [probe, setProbe] = useState(null)
  const [trust, setTrust] = useState('pin')
  const [caPem, setCaPem] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [key, setKey] = useState('')
  const [code, setCode] = useState('')
  const [errors, setErrors] = useState({})
  const [issue, setIssue] = useState(null)
  const [busy, setBusy] = useState(false)
  const [added, setAdded] = useState(null)
  // the address as typed now: a probe's answer counts only for the address it was asked for
  const current = useRef('')

  // the key lives on step 3 only: any way out of it empties the field
  const goTo = (next) => {
    if (next !== 3) setKey('')
    setStep(next)
  }

  const changeUrl = (value) => {
    current.current = value.trim()
    setUrl(value)
    // another address is another certificate: what was confirmed for the old one no longer holds
    setProbe(null)
    setConfirmed(false)
    setErrors((e) => ({ ...e, url: null }))
    setIssue((i) => (i && i.step === 1 ? null : i))
  }

  const connect = async () => {
    const found = {}
    if (!url.trim()) found.url = 'enroll:add.urlMissing'
    else if (!isHttps(url)) found.url = 'enroll:add.urlHttps'
    if (parseLabels(labels).invalid) found.labels = 'enroll:add.labelsInvalid'
    setErrors(found)
    if (found.url || found.labels) return
    setBusy(true)
    setIssue(null)
    const asked = url.trim()
    current.current = asked
    try {
      const data = await api.post('/instances/probe', { url: asked }, { scope: false })
      if (current.current !== asked) return
      setProbe(data)
      setConfirmed(false)
      if (trust === 'system' && !data?.certificate?.trusted_by_system) setTrust('pin')
      goTo(2)
    } catch (error) {
      if (current.current !== asked) return
      const found2 = issueOf(error, { address, url: asked, since: new Date().toLocaleTimeString() })
      if (found2.field) setErrors({ [found2.field]: found2.message })
      else setIssue({ ...found2, step: 1 })
    } finally {
      setBusy(false)
    }
  }

  const next = () => {
    if (!confirmed) return setErrors({ confirm: 'enroll:add.confirmMissing' })
    if (trust === 'ca' && !caPem.trim()) return setErrors({ caPem: 'enroll:add.caInvalid' })
    setErrors({})
    setIssue(null)
    goTo(3)
  }

  const submit = async () => {
    const found = {}
    if (!key) found.key = 'enroll:add.keyMissing'
    else if (!key.startsWith('ucm_ak_')) found.key = 'enroll:add.keyFormat'
    if (!code.trim()) found.code = 'auth:totp.codeMissing'
    setErrors(found)
    if (found.key || found.code) return
    setBusy(true)
    const body = {
      name: name.trim() || hostOf(probe.url),
      url: probe.url,
      api_key: key,
      trust: trust === 'ca' ? { mode: 'ca', ca_pem: caPem } : { mode: trust },
      fingerprint: probe.certificate.fingerprint,
      labels: parseLabels(labels).labels,
    }
    try {
      const data = await api.post('/instances', body, { scope: false, freshCode: code.trim() })
      setKey('')
      setIssue(null)
      setAdded(data)
      toast({ text: t('enroll:add.added', { name: data?.name ?? body.name }) })
      onAdded?.(data)
    } catch (error) {
      const refused = codeRefusal(error)
      if (refused) {
        setErrors({ code: refused })
        return
      }
      const found2 = issueOf(error, { address, url: probe.url, since: new Date().toLocaleTimeString() })
      if (found2.certificate) {
        // the instance presents another certificate now: it is the one to compare, and nothing was confirmed
        setProbe((p) => ({ ...p, certificate: found2.certificate }))
        setConfirmed(false)
      }
      if (found2.field) {
        setErrors({ [found2.field]: found2.message })
        setIssue(null)
      } else {
        setErrors({})
        setIssue(found2)
      }
      if (found2.step !== 3) goTo(found2.step)
    } finally {
      setCode('')
      setBusy(false)
    }
  }

  const onSubmit = (e) => {
    e.preventDefault()
    if (busy) return
    if (step === 1) connect()
    else if (step === 2) next()
    else if (!added) submit()
  }

  // a blocking diagnostic holds the button of its step until what caused it is changed
  const blocked = isBlocking(issue) && issue.step === step
  const close = busy ? undefined : onClose
  const back = <button type="button" className="btn" onClick={() => goTo(step - 1)} disabled={busy}><Icon name="left" />{t('enroll:add.back')}</button>
  const cancel = <button type="button" className="btn" onClick={() => onClose?.()} disabled={busy}>{t('enroll:add.cancel')}</button>
  let actions
  if (added) {
    actions = <button type="button" className="btn pri" onClick={() => onClose?.()}><Icon name="check" />{t('enroll:add.close')}</button>
  } else if (step === 1) {
    actions = (
      <>
        {cancel}
        <button type="submit" form={formId} className="btn pri" disabled={busy || blocked}>
          <Icon name="right" />
          {t(busy ? 'enroll:add.connecting' : 'enroll:add.connect')}
        </button>
      </>
    )
  } else if (step === 2) {
    actions = (
      <>
        {back}
        <span className="grow" />
        {cancel}
        <button type="submit" form={formId} className="btn pri" disabled={busy || !confirmed}>
          <Icon name="right" />
          {t('enroll:add.next')}
        </button>
      </>
    )
  } else {
    actions = (
      <>
        {back}
        <span className="grow" />
        {cancel}
        <button type="submit" form={formId} className="btn pri" disabled={busy || blocked}>
          <Icon name="plus" />
          {t('enroll:add.submit')}
        </button>
      </>
    )
  }

  return (
    <Dialog open title={t('enroll:add.title')} onClose={close} actions={actions}>
      <form id={formId} className="add-wizard" noValidate onSubmit={onSubmit} data-step={step}>
        <p className="muted add-sub">{t('enroll:add.subtitle', { step })}</p>
        <Steps step={step} />
        <Diagnostic issue={issue} />
        {step === 1 ? (
          <>
            <p className="ui-notice">
              <Icon name="info" />
              <span>{address ? t('enroll:add.howTo', { address }) : t('enroll:add.howToNoAddress')}</span>
            </p>
            <Field label={t('enroll:add.name')} hint={t('enroll:add.nameHint')}>
              <input name="name" type="text" className="ui-control" autoComplete="off" value={name} placeholder={hostOf(url.trim())} onChange={(e) => setName(e.target.value)} />
            </Field>
            <Field label={t('enroll:add.url')} hint={t('enroll:add.urlHint')} error={errors.url ? t(errors.url) : null}>
              <input name="url" type="url" aria-invalid={issue?.step === 1 && issue.code ? true : undefined} className="ui-control mono" autoComplete="off" spellCheck={false} autoCapitalize="off" value={url} readOnly={busy} placeholder="https://" onChange={(e) => changeUrl(e.target.value)} />
            </Field>
            <Field label={t('enroll:add.labels')} hint={t('enroll:add.labelsHint')} error={errors.labels ? t(errors.labels) : null}>
              <input name="labels" type="text" className="ui-control" autoComplete="off" spellCheck={false} autoCapitalize="off" value={labels} onChange={(e) => { setLabels(e.target.value); setErrors((x) => ({ ...x, labels: null })) }} />
            </Field>
          </>
        ) : null}
        {step === 2 && probe ? (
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
            <ConfirmFingerprint checked={confirmed} onChange={(v) => { setConfirmed(v); setErrors((x) => ({ ...x, confirm: null })) }} error={errors.confirm} />
          </>
        ) : null}
        {step === 3 && !added ? (
          <>
            <KeyField value={key} onChange={(v) => { setKey(v); setErrors((x) => ({ ...x, key: null })); setIssue((i) => (i && i.step === 3 ? null : i)) }} error={errors.key} />
            <CodeField value={code} onChange={(v) => { setCode(v); setErrors((x) => ({ ...x, code: null })) }} error={errors.code} />
          </>
        ) : null}
        {added ? (
          <>
            <p className="add-lead">{t('enroll:add.checksLead')}</p>
            <Checks instance={added} warnings={added.warnings} address={address} />
          </>
        ) : null}
      </form>
    </Dialog>
  )
}
