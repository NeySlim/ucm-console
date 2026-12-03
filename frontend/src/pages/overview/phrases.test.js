import { readFileSync } from 'node:fs'
import path from 'node:path'
import i18n from '../../i18n/index.js'
import { sentence } from '../instances/posture.js'
import { phrase } from './posture.js'

// Every code of the posture engine (B8) reads through a key of posture:phrase.*, present in English and French.
// vitest runs from frontend/
const backend = path.resolve(process.cwd(), '../backend/ucm_console/posture')
const engine = readFileSync(path.join(backend, 'engine.py'), 'utf8')
const rules = readFileSync(path.join(backend, 'rules.py'), 'utf8')

const block = (name) => rules.slice(rules.indexOf(`${name} =`)).split(/\n\S/)[0]
const stateNames = (text) => [...text.matchAll(/states\.([A-Z_]+)/g)].map((m) => m[1].toLowerCase())
const VERDICT = { OK: 'ok', WATCH: 'watch', ACTION: 'action', UNREAD: 'unread' }

function engineCodes() {
  const out = new Map()
  for (const m of engine.matchAll(/_finding\((\w+), "(\w+)"/g)) out.set(`${m[2]}:${VERDICT[m[1]] ?? 'watch'}`, [m[2], VERDICT[m[1]] ?? 'watch'])
  // codes built from a state name: the availability of an answering instance, and the broken links
  for (const [name, verdict] of [...block('AVAILABILITY_BY_STATE').matchAll(/states\.([A-Z_]+): (\w+)/g)].map((m) => [m[1].toLowerCase(), VERDICT[m[2]]])) {
    out.set(`${name}:${verdict}`, [name, verdict])
  }
  for (const name of stateNames(block('LINK_ACTION_STATES'))) out.set(`link_${name}:action`, [`link_${name}`, 'action'])
  return [...out.values()]
}

const NOW = Date.parse('2026-12-03T18:45:00Z')
const PARAMS = {
  days: 1, nodes: 3, answering_nodes: 2, since: '2026-12-03T18:19:00Z', age_seconds: 600, age_hours: 2, objective_hours: 24,
  last_outcome_at: '2026-12-03T10:00:00Z', behind: 3, current: '3.5', version: '3.4', cas_expiring: 1, cas_total: 2, state: 'down',
}

describe('posture phrases', () => {
  const codes = engineCodes()

  it('reads the engine codes', () => {
    expect(codes.length).toBeGreaterThan(40)
    for (const code of ['ca_expiring_critical', 'backup_no_archive_yet', 'version_older_major', 'link_tls_mismatch', 'up', 'safe_mode', 'nodes_not_read']) {
      expect(codes.map(([c]) => c)).toContain(code)
    }
  })

  it.each(['en', 'fr'])('every engine code has a phrase key in %s', (lng) => {
    const fixed = i18n.getFixedT(lng)
    for (const [code, verdict] of codes) {
      const used = []
      const t = (key, options) => {
        used.push([key, options])
        return fixed(key, options)
      }
      const text = phrase(t, { verdict, code, params: PARAMS }, NOW)
      const own = used.filter(([key]) => key.startsWith('posture:phrase.'))
      expect(own.length, `${code}: no posture:phrase key`).toBeGreaterThan(0)
      for (const [key, options] of used) expect(i18n.exists(key, { lng, ...options }), `${code}: ${key} in ${lng}`).toBe(true)
      expect(text, code).not.toMatch(/posture:/)
    }
  })

  it('one day is singular in English and French', () => {
    const en = i18n.getFixedT('en')
    const fr = i18n.getFixedT('fr')
    const key = { verdict: 'watch', code: 'key_expires_soon', params: { days: 1 } }
    expect(phrase(en, key, NOW)).toBe('Console key expires in 1 day')
    expect(phrase(fr, key, NOW)).toBe('La clé de la console expire dans 1 jour')
    const ca = { verdict: 'action', code: 'ca_expiring_critical', params: { days: 1, cas_expiring: 1 } }
    expect(phrase(en, ca, NOW)).toBe('A CA expires in 1 day')
    const instance = { key_expires_at: new Date(NOW + 1.5 * 86400000).toISOString(), trust_mode: 'pin' }
    expect(sentence(en, { verdict: 'ok', code: 'link_ok', params: {} }, { instance, now: NOW })).toBe('Key valid 1 more day, certificate pinned')
    expect(sentence(fr, { verdict: 'ok', code: 'link_ok', params: {} }, { instance, now: NOW })).toBe('Clé valide encore 1 jour, certificat épinglé')
  })

  it('the instance page speaks with the same phrases as the overview', () => {
    const en = i18n.getFixedT('en')
    for (const [code, verdict] of codes) {
      const finding = { verdict, code, params: PARAMS }
      expect(sentence(en, finding, { now: NOW }), code).toBe(phrase(en, finding, NOW))
    }
  })
})
