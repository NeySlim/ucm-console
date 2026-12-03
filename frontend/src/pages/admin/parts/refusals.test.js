import { ApiError } from '../../../api/client.js'
import { resources } from '../../../i18n/index.js'
import { refusalText } from './refusals.js'

const t = (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key)

describe('refusal words', () => {
  it('says a failure of the console, not a refusal, for an internal error or any 5xx', () => {
    expect(refusalText(t, new ApiError(500, 'internal_error'))).toBe('admin:err.failed')
    expect(refusalText(t, new ApiError(502))).toBe('admin:err.failed')
    expect(refusalText(t, new ApiError(503, 'unavailable'))).toBe('admin:err.failed')
  })

  it('says what an expired session or a lost token asks for', () => {
    expect(refusalText(t, new ApiError(401, 'session_expired'))).toBe('admin:err.sessionExpired')
    expect(refusalText(t, new ApiError(403, 'csrf_refused'))).toBe('admin:err.csrfRefused')
  })

  it('names a refusal it has no words for, and keeps the words it has', () => {
    expect(refusalText(t, new ApiError(400, 'invalid_scope'))).toBe('admin:err.invalidScope')
    expect(refusalText(t, new ApiError(409, 'odd_code'))).toBe('admin:err.other {"code":"odd_code"}')
  })

  it('has its words in every language', () => {
    for (const [language, zones] of Object.entries(resources)) {
      for (const key of ['failed', 'sessionExpired', 'csrfRefused']) expect(zones.admin.err[key], `${language} ${key}`).toBeTruthy()
    }
  })
})
