import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import AuthFrame from '../../auth/AuthFrame.jsx'
import PasswordInput from '../../auth/PasswordInput.jsx'
import { refusalOf } from '../../auth/flow.js'
import Field from '../../components/Field.jsx'

const NOTICES = { expired: 'auth:login.expired', signedOut: 'auth:login.signedOut', network: 'auth:login.network' }

/**
 * Username and password. A refusal reads the same for an unknown account and a wrong password; a lock
 * keeps the button off until it ends; an address outside the access list gets no form at all.
 */
export default function Login({ notice, onAnswer }) {
  const { t } = useTranslation()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [missing, setMissing] = useState({})
  const [refusal, setRefusal] = useState(notice === 'notAllowed' ? { key: 'auth:login.notAllowed' } : null)
  const [busy, setBusy] = useState(false)
  const [lockedUntil, setLockedUntil] = useState(0)
  const userRef = useRef(null)
  const passRef = useRef(null)

  useEffect(() => {
    if (!lockedUntil) return undefined
    const id = setTimeout(() => setLockedUntil(0), Math.max(0, lockedUntil - Date.now()))
    return () => clearTimeout(id)
  }, [lockedUntil])

  const submit = async (e) => {
    e.preventDefault()
    const gaps = { username: !username.trim(), password: !password }
    setMissing(gaps)
    if (gaps.username || gaps.password) {
      ;(gaps.username ? userRef : passRef).current?.focus()
      return
    }
    setBusy(true)
    setRefusal(null)
    try {
      const data = await api.post('/auth/login', { username, password }, { scope: false })
      setPassword('')
      onAnswer(data)
    } catch (error) {
      const found = refusalOf(error)
      setRefusal(found)
      if (error?.status === 429) setLockedUntil(Date.now() + found.params.minutes * 60000)
      setBusy(false)
    }
  }

  if (refusal?.key === 'auth:login.notAllowed') {
    return (
      <AuthFrame title={t('auth:login.title')}>
        <p className="ui-notice is-bad" role="alert">{t('auth:login.notAllowed')}</p>
      </AuthFrame>
    )
  }

  return (
    <AuthFrame title={t('auth:login.title')} lead={t('auth:login.lead')}>
      {NOTICES[notice] ? (
        <p className={`ui-notice${notice === 'network' ? ' is-bad' : ''}`} role="status">
          {t(NOTICES[notice])}
        </p>
      ) : null}
      <form className="auth-form" noValidate onSubmit={submit}>
        <Field label={t('auth:login.username')} error={missing.username ? t('auth:login.usernameMissing') : null}>
          <input ref={userRef} name="username" type="text" autoComplete="username" autoCapitalize="off" spellCheck={false} value={username} onChange={(e) => setUsername(e.target.value)} />
        </Field>
        <Field label={t('auth:login.password')} error={missing.password ? t('auth:login.passwordMissing') : null}>
          <PasswordInput ref={passRef} name="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        {refusal ? (
          <p className="ui-error auth-refusal" role="alert">
            {t(refusal.key, refusal.params)}
          </p>
        ) : null}
        <button type="submit" className="btn pri auth-submit" disabled={busy || lockedUntil > 0}>
          {busy ? t('auth:login.signingIn') : t('auth:login.submit')}
        </button>
      </form>
    </AuthFrame>
  )
}
