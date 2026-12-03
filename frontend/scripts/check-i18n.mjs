#!/usr/bin/env node
// Checks the interface's strings: the same keys and parameters in en and fr, every key the code names
// exists, every key exists because the code names it, no em dash in any text.
// Keys are named in full in the code ('zone:path.to.key'); a plural key `x_one`/`x_other` is used as `x`.
import { readFileSync, readdirSync, statSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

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
export function checkI18n({ localesDir, srcDir }) {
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
  for (const lang of REQUIRED) {
    if (!strings[lang]) errors.push(`no ${lang} locale`)
  }
  const en = strings.en || new Map()
  for (const lang of REQUIRED.filter((l) => l !== 'en' && strings[l])) {
    const other = strings[lang]
    for (const [key, text] of en) {
      if (!other.has(key)) errors.push(`${lang}: missing ${key}`)
      else if (params(text) !== params(other.get(key))) errors.push(`${lang}: ${key} has other parameters than en`)
    }
    for (const key of other.keys()) {
      if (!en.has(key)) errors.push(`${lang}: ${key} is not in en`)
    }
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
  const errors = checkI18n({ localesDir: path.join(root, 'src/i18n/locales'), srcDir: path.join(root, 'src') })
  for (const e of errors) console.error(e)
  if (errors.length) {
    console.error(`check-i18n: ${errors.length} problem(s)`)
    process.exit(1)
  }
  console.log('check-i18n: ok')
}
