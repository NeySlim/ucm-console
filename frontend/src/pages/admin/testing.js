// A fake console API for the tests of the admin and audit pages: `handle(call)` answers each request,
// `call` = { method, path, query, body, headers }; every call is kept in `calls`.
export function fakeApi(handle) {
  const calls = []
  const fetch = async (url, init = {}) => {
    const u = new URL(String(url), 'http://console.test')
    const call = {
      method: init.method || 'GET',
      path: decodeURIComponent(u.pathname.replace(/^\/api\/v1/, '')),
      query: Object.fromEntries(u.searchParams),
      body: init.body ? JSON.parse(init.body) : undefined,
      headers: init.headers || {},
    }
    calls.push(call)
    const [status, body] = (await handle(call)) || [404, { error: { code: 'not_found', message: 'Not found.' } }]
    return new Response(body == null ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
  }
  const writes = () => calls.filter((c) => c.method !== 'GET')
  return { fetch, calls, writes }
}

export const ok = (data, status = 200) => [status, { data }]
export const refuse = (status, code, message = code) => [status, { error: { code, message } }]
export const needsCode = (call) => (call.headers['X-Fresh-Code'] ? null : refuse(403, 'fresh_code_required'))
