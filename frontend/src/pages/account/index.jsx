import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api/client.js'
import BackupCodes from '../../auth/BackupCodes.jsx'
import PasswordInput from '../../auth/PasswordInput.jsx'
import Ago from '../../components/Ago.jsx'
import Card from '../../components/Card.jsx'
import EmptyState from '../../components/EmptyState.jsx'
import Field from '../../components/Field.jsx'
import Icon from '../../components/Icon.jsx'
import PageHeader from '../../components/PageHeader.jsx'
import StepUpDialog from '../../components/StepUpDialog.jsx'
import '../../styles/auth.css'

const ACTIONS = {
  password: (body) => (code) => api.put('/account/password', body, { scope: false, freshCode: code }),
  codes: () => (code) => api.post('/account/backup-codes', undefined, { scope: false, freshCode: code }),
  sessions: () => (code) => api.delete('/account/sessions', { scope: false, freshCode: code }),
}

const BAD_NOTICES = new Set(['common:loadError', 'auth:acc.changedMeanwhile'])

function useAccount() {
  const [state, setState] = useState({ status: 'loading' })
  const load = useCallback(
    () =>
      Promise.all([
        api.get('/auth/session', { scope: false }),
        api.get('/account/backup-codes', { scope: false }),
        api.get('/account/sessions', { scope: false }),
      ]).then(
        ([session, codes, sessions]) =>
          setState({
            status: 'ready',
            since: session?.operator?.second_factor_since ?? null,
            remaining: Number.isInteger(codes?.remaining) ? codes.remaining : null,
            sessions: Array.isArray(sessions) ? sessions : [],
          }),
        () => setState({ status: 'error' }),
      ),
    [],
  )
  useEffect(() => {
    load()
  }, [load])
  return [state, setState, load]
}

/** My account: password, second factor and backup codes, sessions; every change is confirmed by a code. */
export default function Account() {
  const { t, i18n } = useTranslation()
  const [account, setAccount, reload] = useAccount()
  const [current, setCurrent] = useState('')
  const [fresh, setFresh] = useState('')
  const [errors, setErrors] = useState({})
  const [asking, setAsking] = useState(null)
  const [notice, setNotice] = useState(null)
  const [codes, setCodes] = useState(null)

  const askPassword = (e) => {
    e.preventDefault()
    const found = { current: !current ? 'auth:login.passwordMissing' : null, fresh: fresh.length < 12 ? 'auth:enroll.weakPassword' : null }
    setErrors(found)
    if (!found.current && !found.fresh) setAsking('password')
  }

  const done = (result) => {
    const what = asking
    setAsking(null)
    if (what === 'password') {
      setCurrent('')
      setFresh('')
      setNotice('auth:acc.otherClosed')
      reload()
    } else if (what === 'codes') {
      const list = Array.isArray(result?.backup_codes) ? result.backup_codes : []
      setCodes(list)
      setAccount((a) => ({ ...a, remaining: list.length }))
    } else if (what === 'sessions') {
      setNotice('auth:acc.otherClosed')
      reload()
    }
  }

  const failed = (error) => {
    const what = asking
    setAsking(null)
    if (what === 'password' && error?.code === 'refused') return setErrors({ current: 'auth:acc.currentRefused' })
    if (what === 'password' && error?.code === 'weak_password') return setErrors({ fresh: 'auth:enroll.weakPassword' })
    // 409 changed: another change to the password came first; nothing was changed by this one
    if (what === 'password' && error?.code === 'changed') return setNotice('auth:acc.changedMeanwhile')
    setNotice('common:loadError')
  }

  const date = (seconds) =>
    new Intl.DateTimeFormat(i18n.resolvedLanguage || 'en', { dateStyle: 'long' }).format(new Date(seconds * 1000))
  const others = account.status === 'ready' ? account.sessions.filter((s) => !s.current).length : 0

  return (
    <>
      <PageHeader title={t('auth:acc.title')} />
      {notice ? (
        <p className={`ui-notice${BAD_NOTICES.has(notice) ? ' is-bad' : ''}`} role="status">
          {t(notice)}
        </p>
      ) : null}
      {account.status === 'error' ? <EmptyState role="alert">{t('common:loadError')}</EmptyState> : null}
      {account.status === 'loading' ? <EmptyState>{t('common:loading')}</EmptyState> : null}
      {account.status === 'ready' ? (
        <div className="account-groups">
          <Card title={t('auth:acc.password')}>
            <form className="set-form" noValidate onSubmit={askPassword}>
              <Field label={t('auth:acc.current')} error={errors.current ? t(errors.current) : null}>
                <PasswordInput name="current-password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
              </Field>
              <Field label={t('auth:acc.new')} error={errors.fresh ? t(errors.fresh) : null}>
                <PasswordInput name="new-password" autoComplete="new-password" value={fresh} onChange={(e) => setFresh(e.target.value)} />
              </Field>
              <div>
                <button type="submit" className="btn pri">
                  {t('auth:acc.change')}
                </button>
              </div>
            </form>
          </Card>
          <Card title={t('auth:acc.secondFactor')}>
            <ul className="facts">
              <li>
                <span className="st s-ok">
                  <Icon name="shield" />
                </span>
                {account.since ? t('auth:acc.app', { date: date(account.since) }) : null}
              </li>
              <li>
                <span className="st s-na">
                  <Icon name="key" />
                </span>
                {account.remaining == null ? null : t('auth:acc.backupLeft', { count: account.remaining })}
              </li>
            </ul>
            {codes ? (
              <div className="new-codes">
                <h3>{t('auth:enroll.backupTitle')}</h3>
                <p className="muted">{t('auth:enroll.backupLead')}</p>
                <BackupCodes codes={codes} />
              </div>
            ) : null}
            <button type="button" className="btn" onClick={() => setAsking('codes')}>
              <Icon name="refresh" />
              {t('auth:acc.newCodes')}
            </button>
          </Card>
          <Card title={t('auth:acc.sessions')} flush>
            <ul className="sessions">
              {account.sessions.map((s) => (
                <li key={s.id}>
                  <span className="who">
                    <span className="line">
                      <b className="mono">{s.address || ''}</b>
                      {s.current ? <span className="pill t-ok">{t('auth:acc.thisSession')}</span> : null}
                    </span>
                    <span className="muted">{s.user_agent || ''}</span>
                  </span>
                  <span className="when">
                    <Ago at={typeof s.last_seen === 'number' ? s.last_seen * 1000 : null} />
                  </span>
                </li>
              ))}
            </ul>
            <div className="foot-acts">
              <button type="button" className="btn" disabled={others === 0} onClick={() => setAsking('sessions')}>
                <Icon name="out" />
                {t('auth:acc.closeOthers')}
              </button>
            </div>
          </Card>
        </div>
      ) : null}
      <StepUpDialog
        open={asking !== null}
        onConfirm={asking ? ACTIONS[asking]({ current_password: current, new_password: fresh }) : undefined}
        onDone={done}
        onError={failed}
        onClose={() => setAsking(null)}
      />
    </>
  )
}
