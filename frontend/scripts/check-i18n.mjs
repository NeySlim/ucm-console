#!/usr/bin/env node
// Checks the interface's strings: the same keys, parameters and plural forms in every language, every key the code names
// exists, every key exists because the code names it, no em dash in any text.
// Keys are named in full in the code ('zone:path.to.key'); a plural key `x_one`/`x_other` is used as `x`.
import { readFileSync, readdirSync, statSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

export const LANGUAGES = ['en', 'fr', 'de', 'es', 'it', 'ja', 'pt', 'ru', 'uk', 'zh']
// The plural forms each language writes for a counted key (CLDR cardinal categories a whole count can take)
export const PLURAL_FORMS = {
  en: ['one', 'other'], fr: ['one', 'other'], de: ['one', 'other'], es: ['one', 'other'], it: ['one', 'other'],
  pt: ['one', 'other'], ru: ['one', 'few', 'many', 'other'], uk: ['one', 'few', 'many', 'other'], ja: ['other'], zh: ['other'],
}
const FORM = /_(zero|one|two|few|many|other)$/
const REQUIRED = ['en', 'fr']
const EM_DASH = '—'
const CODE = /\.(jsx?|mjs)$/
const SKIP_CODE = /\.test\.(jsx?|mjs)$/

function walk(dir, keep) {
  const out = []
  for (const name of readdirSync(dir)) {
    const full = path.join(dir, name)
    if (statSync(full).isDirectory()) {
      if (name !== 'node_modules' && name !== '__tests__') out.push(...walk(full, keep))
    } else if (keep(full)) out.push(full)
  }
  return out
}

function flatten(obj, prefix, out) {
  for (const [k, v] of Object.entries(obj)) {
    const key = prefix ? `${prefix}.${k}` : k
    if (v && typeof v === 'object' && !Array.isArray(v)) flatten(v, key, out)
    else out.set(key, v)
  }
  return out
}

const params = (text) => [...String(text).matchAll(/\{\{\s*([\w.]+)[^}]*\}\}/g)].map((m) => m[1]).sort().join(',')
const base = (key) => key.replace(/_(zero|one|two|few|many|other)$/, '')

/** Returns the list of problems found in `localesDir` (locales/<lang>/<zone>.json) and the code of `srcDir`. */
export function checkI18n({ localesDir, srcDir, required = REQUIRED }) {
  const errors = []
  const strings = {}
  for (const lang of readdirSync(localesDir).sort()) {
    if (!statSync(path.join(localesDir, lang)).isDirectory()) continue
    strings[lang] = new Map()
    for (const file of readdirSync(path.join(localesDir, lang)).filter((f) => f.endsWith('.json')).sort()) {
      const zone = file.slice(0, -5)
      let data
      try {
        data = JSON.parse(readFileSync(path.join(localesDir, lang, file), 'utf8'))
      } catch (e) {
        errors.push(`${lang}/${file}: not valid JSON (${e.message})`)
        continue
      }
      for (const [k, v] of flatten(data, '', new Map())) {
        strings[lang].set(`${zone}:${k}`, v)
        if (typeof v !== 'string') errors.push(`${lang}/${file}: ${k} is not a string`)
        else if (v.includes(EM_DASH)) errors.push(`${lang}/${file}: ${k} holds an em dash`)
      }
    }
  }
  for (const lang of required) {
    if (!strings[lang]) errors.push(`no ${lang} locale`)
  }
  // A key is counted when English writes it in plural forms; each language then writes its own forms
  const groups = (map) => {
    const out = new Map()
    for (const [key, text] of map) {
      const name = base(key)
      const form = FORM.test(key) ? key.match(FORM)[1] : null
      if (!out.has(name)) out.set(name, new Map())
      out.get(name).set(form, text)
    }
    return out
  }
  const en = strings.en || new Map()
  const enGroups = groups(en)
  for (const lang of Object.keys(strings).filter((l) => l !== 'en')) {
    if (!PLURAL_FORMS[lang]) errors.push(`${lang}: not a language of the console`)
    const other = groups(strings[lang])
    for (const [name, forms] of enGroups) {
      const mine = other.get(name)
      if (!mine) {
        errors.push(`${lang}: missing ${name}`)
        continue
      }
      const counted = forms.has('other')
      const want = counted ? (PLURAL_FORMS[lang] || ['one', 'other']) : [null]
      for (const f of want) {
        if (!mine.has(f)) errors.push(`${lang}: missing ${name}${f ? `_${f}` : ''}`)
      }
      for (const f of mine.keys()) {
        if (!want.includes(f)) errors.push(`${lang}: ${name}${f ? `_${f}` : ''} is not a plural form of ${lang}`)
      }
      const ref = params(forms.get(counted ? 'other' : null))
      for (const [f, text] of mine) {
        if (want.includes(f) && params(text) !== ref) errors.push(`${lang}: ${name}${f ? `_${f}` : ''} has other parameters than en`)
      }
    }
    for (const name of other.keys()) {
      if (!enGroups.has(name)) errors.push(`${lang}: ${name} is not in en`)
    }
  }
  // English itself writes the forms English has
  for (const [name, forms] of enGroups) {
    if (forms.has('other') && !PLURAL_FORMS.en.every((f) => forms.has(f))) errors.push(`en: ${name} lacks a plural form`)
  }
  const zones = new Set([...en.keys()].map((k) => k.split(':')[0]))
  for (const lang of Object.keys(strings)) for (const k of strings[lang].keys()) zones.add(k.split(':')[0])
  const literal = /(['"`])([a-z][A-Za-z0-9]*):([A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*)\1/g
  const used = new Set()
  for (const file of walk(srcDir, (f) => CODE.test(f) && !SKIP_CODE.test(f))) {
    const text = readFileSync(file, 'utf8')
    for (const m of text.matchAll(literal)) {
      if (!zones.has(m[2])) continue
      const key = `${m[2]}:${m[3]}`
      used.add(key)
      const known = [...en.keys()].some((k) => k === key || base(k) === key)
      if (!known) errors.push(`${path.relative(srcDir, file)}: ${key} is used but has no English text`)
    }
  }
  for (const key of en.keys()) {
    if (!used.has(key) && !used.has(base(key))) errors.push(`en: ${key} is never used`)
  }
  return errors
}

const self = fileURLToPath(import.meta.url)
if (process.argv[1] && pathToFileURL(process.argv[1]).href === pathToFileURL(self).href) {
  const root = path.resolve(path.dirname(self), '..')
  // --all: the ten languages must be there (the check run once the translations are written)
  const required = process.argv.includes('--all') ? LANGUAGES : REQUIRED
  const errors = checkI18n({ localesDir: path.join(root, 'src/i18n/locales'), srcDir: path.join(root, 'src'), required })
  for (const e of errors) console.error(e)
  if (errors.length) {
    console.error(`check-i18n: ${errors.length} problem(s)`)
    process.exit(1)
  }
  console.log('check-i18n: ok')
}
