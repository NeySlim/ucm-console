import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import AuthFrame from '../../auth/AuthFrame.jsx'
import { refusalOf, unreachable } from '../../auth/flow.js'
import Field from '../../components/Field.jsx'
import Icon from '../../components/Icon.jsx'
import { useToast } from '../../components/Toast.jsx'
import { initials } from '../../shell/AccountMenu.jsx'

/**
 * The code of the authenticator app (sent by itself at the sixth digit) or a backup code. A refused
 * code and a replayed one read the same; a sign-in that timed out goes back to the password.
 */
export default function SecondFactor({ username, onAnswer, onBack }) {
  const { t } = useTranslation()
  const toast = useToast()
  const [backup, setBackup] = useState(false)
  const [code, setCode] = useState('')
  const [message, setMessage] = useState(null)
  const [busy, setBusy] = useState(false)
  const input = useRef(null)

  useEffect(() => {
    input.current?.focus()
  }, [backup])

  const send = async (value) => {
    if (!value.trim()) {
      setMessage({ key: 'auth:totp.codeMissing' })
      input.current?.focus()
      return
    }
    setBusy(true)
    setMessage(null)
    try {
      const data = await api.post('/auth/second-factor', { code: value.trim() }, { scope: false })
      // the count outlives this page: it is told on the next one
      if (backup && Number.isInteger(data?.backup_codes_left)) {
        toast({ text: t('auth:totp.backupLeft', { count: data.backup_codes_left }), tone: 'warn' })
      }
      onAnswer(data)
    } catch (error) {
      setBusy(false)
      setCode('')
      if (!unreachable(error) && error.code === 'no_pending_sign_in') return onBack('expired')
      const found = refusalOf(error)
      setMessage(found.key === 'auth:login.refused' ? { key: 'auth:totp.refused' } : found)
      input.current?.focus()
    }
  }

  const change = (e) => {
    if (backup) return setCode(e.target.value)
    const digits = e.target.value.replace(/\D/g, '').slice(0, 6)
    setCode(digits)
    if (digits.length === 6 && !busy) send(digits)
  }

  const swap = () => {
    setBackup((b) => !b)
    setCode('')
    setMessage(null)
  }

  return (
    <AuthFrame title={t('auth:totp.title')} lead={t(backup ? 'auth:totp.leadBackup' : 'auth:totp.lead')}>
      <div className="auth-user">
        <span className="avatar" aria-hidden="true">{initials(username)}</span>
        <span>{t('auth:totp.signingInAs', { name: username })}</span>
      </div>
      <form className="auth-form" noValidate onSubmit={(e) => { e.preventDefault(); send(code) }}>
        <Field label={backup ? t('auth:totp.backupCode') : t('auth:totp.code')} error={message ? t(message.key, message.params) : null}>
          {backup ? (
            <input key="backup" ref={input} name="backup-code" type="text" className="ui-control mono" autoComplete="one-time-code" autoCapitalize="characters" spellCheck={false} value={code} onChange={change} />
          ) : (
            <input key="app" ref={input} name="code" type="text" className="ui-control mono" inputMode="numeric" pattern="[0-9]*" maxLength={6} placeholder="000000" autoComplete="one-time-code" value={code} onChange={change} />
          )}
        </Field>
        <button type="submit" className="btn pri auth-submit" disabled={busy}>
          <Icon name="check" />
          {busy ? t('auth:totp.verifying') : t('auth:totp.verify')}
        </button>
      </form>
      <div className="auth-links">
        <button type="button" className="more" onClick={swap}>
          {backup ? t('auth:totp.useApp') : t('auth:totp.useBackup')}
        </button>
        <button type="button" className="more" onClick={() => onBack()}>
          {t('auth:totp.back')}
        </button>
      </div>
    </AuthFrame>
  )
}
