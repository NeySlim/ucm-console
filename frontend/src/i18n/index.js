import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import { readStored, writeStored } from '../storage.js'

// One file per zone and language: locales/<language>/<zone>.json; a new file is picked up here unedited
const files = import.meta.glob('./locales/*/*.json', { eager: true, import: 'default' })

const written = {}
for (const [path, strings] of Object.entries(files)) {
  const [, language, zone] = path.match(/\.\/locales\/([^/]+)\/([^/]+)\.json$/)
  written[language] = { ...written[language], [zone]: strings }
}

const PLURAL = /_(zero|one|two|few|many|other)$/
const keysOf = (obj, prefix = '') =>
  Object.entries(obj).flatMap(([k, v]) => (v && typeof v === 'object' ? keysOf(v, `${prefix}${k}.`) : [`${prefix}${k}`.replace(PLURAL, '')]))
const keySet = (zones) => new Set(Object.entries(zones).flatMap(([zone, strings]) => keysOf(strings).map((k) => `${zone}:${k}`)))

// A language with a key or a zone fewer than English is not offered: it neither enters the menu nor is detected
export function offered(all) {
  const english = keySet(all.en || {})
  return Object.fromEntries(
    Object.entries(all).filter(([code, zones]) => {
      if (code === 'en') return true
      const own = keySet(zones)
      return [...english].every((k) => own.has(k))
    }),
  )
}
export const resources = offered(written)
export const zones = [...new Set(Object.values(resources).flatMap((r) => Object.keys(r)))].sort()

// Endonyms: a language is named in itself, whatever the language shown
const NAMES = {
  en: 'English', fr: 'Français', de: 'Deutsch', es: 'Español', it: 'Italiano',
  ja: '日本語', pt: 'Português', ru: 'Русский', uk: 'Українська', zh: '中文',
}
export const languages = Object.keys(resources)
  .sort((a, b) => (a === 'en' ? -1 : b === 'en' ? 1 : a.localeCompare(b)))
  .map((code) => ({ code, name: NAMES[code] || code }))

export const LANGUAGE_KEY = 'ucm-console-language'

/** The stored choice, else the first browser language the console has, else English. */
export function detectLanguage(browserLanguages) {
  const stored = readStored(LANGUAGE_KEY)
  if (stored && resources[stored]) return stored
  const asked = browserLanguages ?? (typeof navigator === 'undefined' ? [] : navigator.languages || [navigator.language])
  for (const tag of asked) {
    const base = String(tag || '').toLowerCase().split('-')[0]
    if (resources[base]) return base
  }
  return 'en'
}

i18n.on('languageChanged', (lng) => {
  if (typeof document !== 'undefined') document.documentElement.lang = i18n.resolvedLanguage || lng
})

i18n.use(initReactI18next).init({
  resources,
  lng: detectLanguage(),
  fallbackLng: 'en',
  ns: zones,
  defaultNS: 'common',
  initAsync: false,
  returnNull: false,
  // React escapes every text it renders; nothing from i18n or the API is inserted as HTML
  interpolation: { escapeValue: false },
})

export function setLanguage(code) {
  if (!resources[code]) return Promise.resolve()
  writeStored(LANGUAGE_KEY, code)
  return i18n.changeLanguage(code)
}

export default i18n
