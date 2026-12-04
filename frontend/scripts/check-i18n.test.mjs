// @vitest-environment node
import { cpSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync, mkdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { LANGUAGES, PLURAL_FORMS, checkI18n } from './check-i18n.mjs'

const root = fileURLToPath(new URL('..', import.meta.url))
const real = { localesDir: path.join(root, 'src/i18n/locales'), srcDir: path.join(root, 'src') }
let work

// A copy of the repository's code with English and French only, to break one thing at a time whatever languages exist
function copy() {
  work = mkdtempSync(path.join(tmpdir(), 'check-i18n-'))
  const localesDir = path.join(work, 'src/i18n/locales')
  cpSync(real.srcDir, path.join(work, 'src'), { recursive: true })
  for (const lang of readdirSync(localesDir)) {
    if (!['en', 'fr'].includes(lang)) rmSync(path.join(localesDir, lang), { recursive: true })
  }
  return { localesDir, srcDir: path.join(work, 'src') }
}
const edit = (file, fn) => writeFileSync(file, JSON.stringify(fn(JSON.parse(readFileSync(file, 'utf8'))), null, 2))

// A language written by copying French, its plural keys given the forms of `code`
function addLanguage(dirs, code) {
  const from = path.join(dirs.localesDir, 'fr')
  const to = path.join(dirs.localesDir, code)
  mkdirSync(to)
  const reform = (obj) => {
    const out = {}
    for (const [k, v] of Object.entries(obj)) {
      if (v && typeof v === 'object') out[k] = reform(v)
      else if (k.endsWith('_one') || k.endsWith('_other')) {
        const name = k.replace(/_(one|other)$/, '')
        const other = obj[`${name}_other`]
        for (const f of PLURAL_FORMS[code]) out[`${name}_${f}`] = other
      } else out[k] = v
    }
    return out
  }
  for (const file of readdirSync(from)) writeFileSync(path.join(to, file), JSON.stringify(reform(JSON.parse(readFileSync(path.join(from, file), 'utf8')))))
}
const firstKey = (obj, test, prefix = '') => {
  for (const [k, v] of Object.entries(obj)) {
    if (v && typeof v === 'object') {
      const found = firstKey(v, test, `${prefix}${k}.`)
      if (found) return found
    } else if (test(k, v)) return `${prefix}${k}`
  }
  return null
}
const without = (obj, dotted, drop) => {
  const parts = dotted.split('.')
  let node = obj
  for (const part of parts.slice(0, -1)) node = node[part]
  drop(node, parts.at(-1))
  return obj
}

afterEach(() => {
  if (work) rmSync(work, { recursive: true, force: true })
  work = null
})

describe('check-i18n', () => {
  it('passes on the repository strings in the ten languages', () => {
    expect(checkI18n({ ...real, required: LANGUAGES })).toEqual([])
  })

  it('fails on a missing French key', () => {
    const dirs = copy()
    edit(path.join(dirs.localesDir, 'fr/shell.json'), (s) => {
      delete s.nav.backups
      return s
    })
    expect(checkI18n(dirs)).toEqual(['fr: missing shell:nav.backups'])
  })

  it('fails on an em dash', () => {
    const dirs = copy()
    edit(path.join(dirs.localesDir, 'en/common.json'), (s) => ({ ...s, loading: 'Loading — please wait' }))
    expect(checkI18n(dirs)).toEqual(['en/common.json: loading holds an em dash'])
  })

  it('fails on a dead key and on a key used without a text', () => {
    const dirs = copy()
    edit(path.join(dirs.localesDir, 'en/shell.json'), (s) => ({ ...s, unused: 'Nobody reads me' }))
    edit(path.join(dirs.localesDir, 'fr/shell.json'), (s) => ({ ...s, unused: 'Personne' }))
    mkdirSync(path.join(dirs.srcDir, 'probe'))
    writeFileSync(path.join(dirs.srcDir, 'probe/Probe.jsx'), "export const x = (t) => t('shell:notWritten')\n")
    expect(checkI18n(dirs).sort()).toEqual(['en: shell:unused is never used', 'probe/Probe.jsx: shell:notWritten is used but has no English text'])
  })

  it('asks for the ten languages with --all and says which are missing', () => {
    const errors = checkI18n({ ...copy(), required: LANGUAGES })
    expect(errors).toEqual(LANGUAGES.filter((l) => !['en', 'fr'].includes(l)).map((l) => `no ${l} locale`))
  })

  it('passes on German and Russian written with their plural forms', () => {
    const dirs = copy()
    addLanguage(dirs, 'de')
    addLanguage(dirs, 'ru')
    addLanguage(dirs, 'ja')
    expect(checkI18n({ ...dirs, required: ['en', 'fr', 'de', 'ru', 'ja'] })).toEqual([])
  })

  it('fails on a parameter removed from a German key', () => {
    const dirs = copy()
    addLanguage(dirs, 'de')
    const file = path.join(dirs.localesDir, 'de/overview.json')
    const data = JSON.parse(readFileSync(file, 'utf8'))
    const key = firstKey(data, (k, v) => !/_(one|other)$/.test(k) && /\{\{\w+\}\}/.test(v))
    edit(file, (s) => without(s, key, (node, k) => { node[k] = node[k].replace(/\{\{\w+\}\}/, '') }))
    expect(checkI18n(dirs)).toEqual([`de: overview:${key} has other parameters than en`])
  })

  it('fails on a Russian plural form removed', () => {
    const dirs = copy()
    addLanguage(dirs, 'ru')
    const file = path.join(dirs.localesDir, 'ru/posture.json')
    const key = firstKey(JSON.parse(readFileSync(file, 'utf8')), (k) => k.endsWith('_many'))
    expect(key).toBeTruthy()
    edit(file, (s) => without(s, key, (node, k) => delete node[k]))
    expect(checkI18n(dirs)).toEqual([`ru: missing posture:${key}`])
  })

  it('fails on a plural form the language does not use', () => {
    const dirs = copy()
    addLanguage(dirs, 'zh')
    const file = path.join(dirs.localesDir, 'zh/posture.json')
    const key = firstKey(JSON.parse(readFileSync(file, 'utf8')), (k) => k.endsWith('_other'))
    expect(key).toBeTruthy()
    edit(file, (s) => without(s, key, (node, k) => { node[k.replace('_other', '_one')] = node[k] }))
    expect(checkI18n(dirs)).toEqual([`zh: posture:${key.replace('_other', '_one')} is not a plural form of zh`])
  })
})
