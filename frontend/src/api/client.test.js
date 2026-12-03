import { ApiError, api, resetSignInRedirect, setCsrfToken } from './client.js'
import { configureScope } from '../scope/store.js'
import { fakeFetch } from '../test-utils.jsx'

let assign
beforeEach(() => {
  configureScope({ username: 'probe', wholeFleet: true, labels: [] })
  setCsrfToken(null)
  resetSignInRedirect()
  assign = vi.fn()
  vi.stubGlobal('location', { pathname: '/instances/7', search: '?tab=nodes', assign })
})
afterEach(() => vi.unstubAllGlobals())

describe('api client', () => {
  it('sends the CSRF token on writes', async () => {
    const fetch = fakeFetch({ '/alerts/3/acknowledge': [200, { data: { ok: true } }], '/alerts': [200, { data: [] }] })
    vi.stubGlobal('fetch', fetch)
    setCsrfToken('t0k3n')
    await api.post('/alerts/3/acknowledge', { note: 'seen' })
    await api.get('/alerts')
    const [write, read] = fetch.calls
    expect(write.init.method).toBe('POST')
    expect(write.init.headers['X-CSRF-Token']).toBe('t0k3n')
    expect(write.init.headers['Content-Type']).toBe('application/json')
    expect(write.init.body).toBe('{"note":"seen"}')
    expect(write.init.credentials).toBe('same-origin')
    expect(read.init.headers['X-CSRF-Token']).toBeUndefined()
    for (const method of ['put', 'patch']) {
      await api[method]('/alerts/3/acknowledge', {})
      expect(fetch.calls.at(-1).init.headers['X-CSRF-Token']).toBe('t0k3n')
    }
    await api.delete('/alerts/3/acknowledge')
    expect(fetch.calls.at(-1).init.headers['X-CSRF-Token']).toBe('t0k3n')
  })

  it('redirects to sign-in on 401', async () => {
    vi.stubGlobal('fetch', fakeFetch({ '/collector': [401, { error: { code: 'unauthenticated', message: 'Sign in.' } }] }))
    await expect(api.get('/collector')).rejects.toMatchObject({ status: 401, code: 'unauthenticated' })
    expect(assign).toHaveBeenCalledWith('/sign-in?next=%2Finstances%2F7%3Ftab%3Dnodes')
    assign.mockClear()
    await expect(api.get('/collector', { signInOn401: false })).rejects.toBeInstanceOf(ApiError)
    expect(assign).not.toHaveBeenCalled()
    vi.stubGlobal('location', { pathname: '/sign-in', search: '', assign })
    await expect(api.get('/collector')).rejects.toBeInstanceOf(ApiError)
    expect(assign).not.toHaveBeenCalled()
  })

  it('leaves the 401 of the sign-in routes to their caller', async () => {
    const refusals = {
      '/auth/login': 'refused',
      '/auth/second-factor': 'no_pending_sign_in',
      '/auth/enroll/password': 'not_enrolling',
    }
    vi.stubGlobal('fetch', fakeFetch(Object.fromEntries(Object.entries(refusals).map(([p, code]) => [p, [401, { error: { code, message: 'No.' } }]]))))
    for (const [path, code] of Object.entries(refusals)) {
      await expect(api.post(path, {}, { scope: false })).rejects.toMatchObject({ status: 401, code })
    }
    expect(assign).not.toHaveBeenCalled()
  })

  it('tells sign-in that the session expired', async () => {
    vi.stubGlobal('fetch', fakeFetch({ '/alerts': [401, { error: { code: 'session_expired', message: 'Sign in again.' } }] }))
    await expect(api.get('/alerts')).rejects.toMatchObject({ status: 401, code: 'session_expired' })
    expect(assign).toHaveBeenCalledWith('/sign-in?next=%2Finstances%2F7%3Ftab%3Dnodes&reason=expired')
  })

  it('keeps the expired reason when parallel requests get 401', async () => {
    // The server says session_expired to the first request only; the others get unauthenticated.
    for (const [first, second] of [
      ['/alerts', '/collector'],
      ['/collector', '/alerts'],
    ]) {
      const local = vi.fn()
      vi.stubGlobal('location', { pathname: '/alerts', search: '', assign: local })
      vi.stubGlobal(
        'fetch',
        fakeFetch({
          '/alerts': [401, { error: { code: 'session_expired', message: 'Sign in again.' } }],
          '/collector': [401, { error: { code: 'unauthenticated', message: 'Sign in.' } }],
        }),
      )
      await Promise.allSettled([api.get(first), api.get(second), api.get('/collector')])
      expect(local.mock.calls.at(-1)).toEqual(['/sign-in?next=%2Falerts&reason=expired'])
      expect(local.mock.calls.length).toBeLessThanOrEqual(2)
    }
  })

  it('redirects again on a page restored from the back-forward cache', async () => {
    vi.stubGlobal('fetch', fakeFetch({ '/collector': [401, { error: { code: 'unauthenticated', message: 'Sign in.' } }] }))
    await expect(api.get('/collector')).rejects.toMatchObject({ status: 401 })
    await expect(api.get('/collector')).rejects.toMatchObject({ status: 401 })
    expect(assign).toHaveBeenCalledTimes(1)
    window.dispatchEvent(Object.assign(new Event('pageshow'), { persisted: true }))
    await expect(api.get('/collector')).rejects.toMatchObject({ status: 401 })
    expect(assign).toHaveBeenCalledTimes(2)
  })

  it('sends a fresh code when the action asks for one', async () => {
    const fetch = fakeFetch({ '/account/backup-codes': [200, { data: { backup_codes: [] } }] })
    vi.stubGlobal('fetch', fetch)
    await api.post('/account/backup-codes', undefined, { freshCode: ' 123456 ' })
    await api.post('/account/backup-codes')
    expect(fetch.calls[0].init.headers['X-Fresh-Code']).toBe('123456')
    expect(fetch.calls[1].init.headers['X-Fresh-Code']).toBeUndefined()
  })

  it('unwraps data and error', async () => {
    vi.stubGlobal(
      'fetch',
      fakeFetch({
        '/settings': [200, { data: { poll_interval: 60 } }],
        '/instances/9': [404, { error: { code: 'not_found', message: 'This instance is not in your scope.' } }],
        '/broken': [500, null],
      }),
    )
    await expect(api.get('/settings')).resolves.toEqual({ poll_interval: 60 })
    const err = await api.get('/instances/9').catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 404, code: 'not_found', message: 'This instance is not in your scope.' })
    await expect(api.get('/broken')).rejects.toMatchObject({ status: 500, code: 'error' })
  })
})
