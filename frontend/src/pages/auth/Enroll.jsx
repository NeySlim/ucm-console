import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import AuthFrame from '../../auth/AuthFrame.jsx'
import BackupCodes from '../../auth/BackupCodes.jsx'
import PasswordInput from '../../auth/PasswordInput.jsx'
import { unreachable } from '../../auth/flow.js'
import Field from '../../components/Field.jsx'
import Icon from '../../components/Icon.jsx'

const PASSWORD_ERRORS = { weak_password: 'auth:enroll.weakPassword', same_password: 'auth:enroll.samePassword' }
// a refusal without its own message (409, 429…) says so, never a wrong password or code
const UNKNOWN_REFUSAL = 'auth:enroll.failed'

function NewPassword({ onAnswer, onLost }) {
  const { t } = useTranslation()
  const [password, setPassword] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const submit = async (e) => {
    e.preventDefault()
    if (password.length < 12) return setError('auth:enroll.weakPassword')
    setBusy(true)
    setError(null)
    try {
      onAnswer(await api.post('/auth/enroll/password', { new_password: password }, { scope: false }))
    } catch (err) {
      setBusy(false)
      if (!unreachable(err) && err.code === 'not_enrolling') return onLost()
      setError(unreachable(err) ? 'auth:login.network' : PASSWORD_ERRORS[err.code] || UNKNOWN_REFUSAL)
    }
  }
  return (
    <AuthFrame title={t('auth:enroll.newPassword')} lead={t('auth:enroll.newPasswordLead')}>
      <form className="auth-form" noValidate onSubmit={submit}>
        <Field label={t('auth:acc.new')} error={error ? t(error) : null}>
          <PasswordInput name="new-password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <button type="submit" className="btn pri auth-submit" disabled={busy}>
          {t('auth:enroll.confirm')}
        </button>
      </form>
    </AuthFrame>
  )
}

// One request per mount, even when React runs the effect twice: the last secret asked for is the one kept.
function useSecret(onLost) {
  const [secret, setSecret] = useState(null)
  const [failed, setFailed] = useState(false)
  const asked = useRef(null)
  const lost = useRef(onLost)
  useEffect(() => {
    lost.current = onLost
  })
  useEffect(() => {
    let live = true
    if (!asked.current) asked.current = api.post('/auth/enroll/totp', undefined, { scope: false })
    asked.current.then(
      (data) => live && setSecret(data),
      (err) => {
        if (!live) return
        if (!unreachable(err) && err.code === 'not_enrolling') lost.current()
        else setFailed(true)
      },
    )
    return () => {
      live = false
    }
  }, [])
  return { secret, failed }
}

function SetUp({ onCodes, onLost }) {
  const { t } = useTranslation()
  const { secret, failed } = useSecret(onLost)
  const [code, setCode] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const key = secret?.secret || ''
  const grouped = key.replace(/(.{4})(?=.)/g, '$1 ')

  const submit = async (e) => {
    e.preventDefault()
    if (!/^\d{6}$/.test(code.trim())) return setError('auth:totp.codeMissing')
    setBusy(true)
    setError(null)
    try {
      const data = await api.post('/auth/enroll/totp/confirm', { code: code.trim() }, { scope: false })
      onCodes(Array.isArray(data?.backup_codes) ? data.backup_codes : [])
    } catch (err) {
      setBusy(false)
      setCode('')
      if (!unreachable(err) && err.code === 'not_enrolling') return onLost()
      setError(unreachable(err) ? 'auth:login.network' : err.code === 'refused' ? 'auth:totp.refused' : UNKNOWN_REFUSAL)
    }
  }

  return (
    <AuthFrame title={t('auth:enroll.title')} lead={t('auth:enroll.lead')} wide>
      {failed ? <p className="ui-notice is-bad" role="alert">{t('auth:login.network')}</p> : null}
      <ol className="enroll-steps">
        <li>
          <p>{t('auth:enroll.step1')}</p>
          <div className="enroll-key">
            <div className="qr">{secret?.qr_code ? <img src={secret.qr_code} alt={t('auth:enroll.qrAlt')} width="168" height="168" /> : null}</div>
            <div className="by-hand">
              <span className="muted">{t('auth:enroll.secret')}</span>
              <code className="secret mono" data-secret={key}>{grouped}</code>
              <button type="button" className="btn sm" disabled={!key} onClick={() => navigator.clipboard?.writeText(key).catch(() => {})}>
                <Icon name="file" />
                {t('auth:enroll.copySecret')}
              </button>
            </div>
          </div>
        </li>
        <li>
          <p>{t('auth:enroll.step2')}</p>
          <form className="enroll-confirm" noValidate onSubmit={submit}>
            <Field label={t('auth:totp.code')} error={error ? t(error) : null}>
              <input name="code" type="text" className="ui-control mono" inputMode="numeric" pattern="[0-9]*" maxLength={6} placeholder="000000" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))} />
            </Field>
            <button type="submit" className="btn pri" disabled={busy || !key}>
              <Icon name="check" />
              {t('auth:enroll.confirm')}
            </button>
          </form>
        </li>
      </ol>
    </AuthFrame>
  )
}

function Codes({ codes, onDone }) {
  const { t } = useTranslation()
  const [saved, setSaved] = useState(false)
  return (
    <AuthFrame title={t('auth:enroll.backupTitle')} lead={t('auth:enroll.backupLead')} wide>
      <BackupCodes codes={codes} />
      <label className="ui-check-line">
        <input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} />
        <span>{t('auth:enroll.saved')}</span>
      </label>
      <button type="button" className="btn pri auth-submit" disabled={!saved} onClick={onDone}>
        <Icon name="right" />
        {t('auth:enroll.continue')}
      </button>
    </AuthFrame>
  )
}

/**
 * First access: a temporary password is replaced first, then the second factor is set up, then the
 * backup codes are shown once. Nothing else of the console opens before the confirmation.
 */
export default function Enroll({ mustChange, onDone, onLost }) {
  const [step, setStep] = useState(mustChange ? 'password' : 'setup')
  const [codes, setCodes] = useState(null)
  if (step === 'password') {
    return <NewPassword onLost={onLost} onAnswer={(data) => (data?.state === 'active' ? onDone() : setStep('setup'))} />
  }
  if (step === 'codes') return <Codes codes={codes} onDone={onDone} />
  return (
    <SetUp
      onLost={onLost}
      onCodes={(list) => {
        setCodes(list)
        setStep('codes')
      }}
    />
  )
}
