import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { useTranslation } from 'react-i18next'
import { api, resetSignInRedirect, setCsrfToken } from '../../api/client.js'
import AuthFrame from '../../auth/AuthFrame.jsx'
import { safeNext, stepOf, unreachable } from '../../auth/flow.js'
import Enroll from './Enroll.jsx'
import Login from './Login.jsx'
import SecondFactor from './SecondFactor.jsx'

const REASONS = { expired: 'expired', 'signed-out': 'signedOut' }

/**
 * /sign-in: the step comes from the server's session (GET /auth/session), so a reload or a redirect
 * from any page resumes the pending step; an active session goes on to `next`.
 */
export default function SignIn() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [step, setStep] = useState({ name: 'loading' })
  const next = safeNext(params.get('next'))
  const reason = REASONS[params.get('reason')]

  const finish = useCallback(() => navigate(next, { replace: true }), [navigate, next])

  const read = useCallback(
    (notice) =>
      api
        .get('/auth/session', { scope: false, signInOn401: false })
        .then((data) => {
          setCsrfToken(data?.csrf_token)
          const found = stepOf(data)
          if (found.name === 'done') return finish()
          setStep(found.name === 'login' ? { name: 'login', notice: found.expired ? 'expired' : notice } : found)
        })
        .catch((error) => {
          const blocked = !unreachable(error) && error.code === 'network_not_allowed'
          setStep({ name: 'login', notice: blocked ? 'notAllowed' : 'network' })
        }),
    [finish],
  )

  useEffect(() => {
    resetSignInRedirect()
    read(reason)
  }, [read, reason])

  const onLost = useCallback(() => read('expired'), [read])

  const answered = (data) => {
    if (typeof data?.csrf_token === 'string') setCsrfToken(data.csrf_token)
    const found = stepOf(data)
    if (found.name === 'done') return finish()
    setStep(found.name === 'login' ? { name: 'login' } : found)
  }

  const back = async (notice) => {
    try {
      await api.post('/auth/logout', undefined, { scope: false, signInOn401: false })
    } catch {
      // the form comes back either way; the server closes what it still holds
    }
    setStep({ name: 'login', notice })
  }

  switch (step.name) {
    case 'secondFactor':
      return <SecondFactor key="2f" username={step.username} onAnswer={answered} onBack={back} />
    case 'enroll':
      return <Enroll key="enroll" mustChange={step.mustChange} onDone={finish} onLost={onLost} />
    case 'login':
      return <Login key={`login-${step.notice || ''}`} notice={step.notice} onAnswer={answered} />
    default:
      return <AuthFrame title={t('common:page.signIn')} />
  }
}
