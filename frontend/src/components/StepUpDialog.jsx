import { useEffect, useId, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { isStepUpRefusal, stepUpLockMinutes } from '../auth/stepup.js'
import Dialog from './Dialog.jsx'
import Field from './Field.jsx'
import Icon from './Icon.jsx'

/**
 * Confirms an action with a fresh code. `onConfirm(code)` sends the action with that code (option
 * `freshCode` of the API client); a refused code or a sign-in lock keeps the dialog open with its message, anything
 * else ends in `onDone(result)` or `onError(error)`. An action's own dialog passes its content as children;
 * `disabled` holds the confirmation while that content says why the action cannot be sent.
 */
export default function StepUpDialog({ open, ...rest }) {
  // mounted while open only: each opening starts with an empty field
  return open ? <StepUp {...rest} /> : null
}

function StepUp({ title, lead, confirmLabel, disabled = false, onConfirm, onDone, onError, onClose, children }) {
  const { t } = useTranslation()
  const [code, setCode] = useState('')
  const [message, setMessage] = useState(null)
  const [busy, setBusy] = useState(false)
  const input = useRef(null)

  // after the dialog's own focus on its first control: the code is what the operator types
  useEffect(() => {
    input.current?.focus()
  }, [])

  const submit = async (e) => {
    e.preventDefault()
    if (busy || disabled) return
    if (!code.trim()) return setMessage('auth:totp.codeMissing')
    setBusy(true)
    setMessage(null)
    let result
    try {
      result = await onConfirm(code.trim())
    } catch (error) {
      setBusy(false)
      setCode('')
      const minutes = stepUpLockMinutes(error)
      if (isStepUpRefusal(error) || minutes) {
        // a lock is said as such: the code may have been right
        setMessage(minutes ? { key: 'auth:login.locked', params: { minutes } } : 'auth:stepup.refused')
        input.current?.focus()
        return
      }
      return onError?.(error)
    }
    setBusy(false)
    onDone?.(result)
  }

  const formId = useId()
  return (
    <Dialog
      open
      title={title || t('auth:stepup.title')}
      onClose={busy ? undefined : onClose}
      actions={
        <button type="submit" form={formId} className="btn pri" disabled={busy || disabled}>
          <Icon name="check" />
          {confirmLabel || t('auth:stepup.confirm')}
        </button>
      }
    >
      {children}
      <form id={formId} className="stepup" noValidate onSubmit={submit}>
        <p className="muted">{lead || t('auth:stepup.lead')}</p>
        <Field label={t('auth:stepup.code')} error={message ? (typeof message === 'string' ? t(message) : t(message.key, message.params)) : null}>
          <input ref={input} name="fresh-code" type="text" className="ui-control mono" autoComplete="one-time-code" autoCapitalize="off" spellCheck={false} value={code} onChange={(e) => setCode(e.target.value)} />
        </Field>
      </form>
    </Dialog>
  )
}
