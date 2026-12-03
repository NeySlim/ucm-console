import { readFileSync } from 'node:fs'
import path from 'node:path'
import { EXPIRY_THRESHOLDS, urgencyOf } from './urgency.js'

// vitest runs from frontend/: the thresholds of the verdicts, as the posture engine names them
const rules = readFileSync(path.resolve(process.cwd(), '../backend/ucm_console/posture/rules.py'), 'utf8')
const rule = (name) => Number(new RegExp(`^${name} = (\\d+)`, 'm').exec(rules)[1])

describe('expiry urgency', () => {
  it('uses the thresholds of the posture verdicts', () => {
    expect(EXPIRY_THRESHOLDS).toEqual({
      ca: { bad: rule('CA_EXPIRY_CRITICAL_DAYS'), warn: rule('CA_EXPIRY_WARNING_DAYS') },
      console_key: { bad: null, warn: rule('KEY_WATCH_DAYS') },
      tls_certificate: { bad: null, warn: rule('TLS_WATCH_DAYS') },
    })
  })

  it.each([
    ['ca', 21, 'bad'], ['ca', 89, 'bad'], ['ca', 90, 'warn'], ['ca', 364, 'warn'], ['ca', 400, ''],
    // a console key or a TLS certificate is never an action (posture/engine.py): a watch, even expired
    ['console_key', -1, 'warn'], ['console_key', 9, 'warn'], ['console_key', 14, ''],
    ['tls_certificate', -3, 'warn'], ['tls_certificate', 34, 'warn'], ['tls_certificate', 45, ''], ['other', 1, ''],
  ])('%s in %i days: %s', (kind, days, tone) => {
    expect(urgencyOf(kind, days)).toBe(tone)
  })
})
