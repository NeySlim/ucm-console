import { createContext, useContext, useEffect, useState } from 'react'
import { api, redirectToSignIn, setCsrfToken } from '../api/client.js'
import { configureScope } from '../scope/store.js'

/*
 * The signed-in operator, read once from GET /api/v1/auth/session (docs/API.md), which answers 200 with
 * `state`: anonymous, expired, second_factor, enrollment or active. Only `active` opens the shell; any
 * other state goes to sign-in, which carries on the pending step. `scope` is served with an active
 * session only; when it is absent the shell offers no choice and sends no scope parameter.
 */
export const SessionContext = createContext({ status: 'loading', operator: null, scope: null })

export function normalizeSession(data) {
  if (data?.state !== 'active') return { status: 'signedOut', state: String(data?.state ?? ''), operator: null, scope: null }
  const operator = data?.operator || {}
  const scope = data?.scope || {}
  return {
    status: 'ready',
    operator: {
      username: String(operator.username ?? ''),
      name: String(operator.display_name || operator.username || ''),
      role: String(operator.role ?? ''),
    },
    scope: {
      wholeFleet: !!scope.whole_fleet,
      instances: typeof scope.instances === 'number' ? scope.instances : null,
      labels: (scope.labels || [])
        .map((l) => (typeof l === 'string' ? { name: l } : l))
        .filter((l) => l && typeof l.name === 'string')
        .map((l) => ({ name: l.name, instances: typeof l.instances === 'number' ? l.instances : null })),
    },
    csrfToken: typeof data?.csrf_token === 'string' ? data.csrf_token : null,
  }
}

/** Applies a session to the stores that depend on it (CSRF token, scope choices). */
export function adoptSession(session) {
  setCsrfToken(session.csrfToken)
  configureScope({ username: session.operator.username, wholeFleet: session.scope.wholeFleet, labels: session.scope.labels })
}

export function SessionProvider({ children }) {
  const [session, setSession] = useState({ status: 'loading', operator: null, scope: null })
  useEffect(() => {
    let live = true
    api
      .get('/auth/session', { scope: false })
      .then((data) => {
        const s = normalizeSession(data)
        if (!live) return
        if (s.status === 'signedOut') redirectToSignIn(s.state === 'expired' ? 'expired' : undefined)
        else adoptSession(s)
        setSession(s)
      })
      .catch((error) => {
        if (live) setSession({ status: error?.status === 401 ? 'signedOut' : 'error', operator: null, scope: null })
      })
    return () => {
      live = false
    }
  }, [])
  return <SessionContext.Provider value={session}>{children}</SessionContext.Provider>
}

export function useSession() {
  return useContext(SessionContext)
}
