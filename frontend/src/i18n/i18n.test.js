import i18n, { detectLanguage, languages, offered, resources, setLanguage } from './index.js'
import { LANGUAGES } from '../../scripts/check-i18n.mjs'

describe('i18n', () => {
  it('falls back to English', async () => {
    expect(detectLanguage(['ko-KR', 'nl'])).toBe('en')
    expect(detectLanguage([])).toBe('en')
    expect(detectLanguage(['fr-CA', 'en'])).toBe('fr')
    await i18n.changeLanguage('ko')
    expect(i18n.t('shell:nav.overview')).toBe('Overview')
    await i18n.changeLanguage('fr')
    expect(i18n.t('shell:nav.overview')).toBe('Vue d’ensemble')
    // a key no French file has yet reads in English
    i18n.addResource('en', 'shell', 'probeOnlyInEnglish', 'English only')
    expect(i18n.t('shell:probeOnlyInEnglish')).toBe('English only')
    expect(languages.map((l) => l.code).sort()).toEqual([...LANGUAGES].sort())
  })

  it('offers a language only when it has every key of English', () => {
    const en = { common: { ok: 'OK', n_one: '{{count}} item', n_other: '{{count}} items' }, shell: { a: { b: 'B' } } }
    const complete = { common: { ok: 'D', n_other: 'x {{count}}' }, shell: { a: { b: 'b' } } }
    const noKey = { common: { ok: 'D', n_other: 'x' }, shell: { a: {} } }
    const noZone = { common: { ok: 'D', n_other: 'x' } }
    expect(Object.keys(offered({ en, de: complete, ja: noKey, uk: noZone }))).toEqual(['en', 'de'])
  })

  it('keeps the chosen language and survives a storage that throws', async () => {
    await setLanguage('fr')
    expect(window.localStorage.getItem('ucm-console-language')).toBe('fr')
    expect(detectLanguage(['en'])).toBe('fr')
    const get = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('storage disabled')
    })
    expect(detectLanguage(['en'])).toBe('en')
    get.mockRestore()
  })

  it('every French sentence is translated', () => {
    const flat = (obj, prefix = '') => Object.entries(obj).flatMap(([k, v]) => (v && typeof v === 'object' ? flat(v, `${prefix}${k}.`) : [[`${prefix}${k}`, v]]))
    const untranslated = []
    for (const ns of Object.keys(resources.en)) {
      const fr = Object.fromEntries(flat(resources.fr[ns] || {}))
      for (const [key, text] of flat(resources.en[ns])) {
        // a sentence of three words or more, product name aside, reads the same only if left in English
        if (fr[key] === text && text.replace(/UCM Console|\{\{\w+\}\}/g, '').trim().split(/\s+/).length >= 3) untranslated.push(`${ns}:${key}`)
      }
    }
    expect(untranslated).toEqual([])
  })

  it('names each column of the inventory once in every language', () => {
    const twice = Object.entries(resources).filter(([, zones]) => {
      const heads = Object.values(zones.instances.col)
      return new Set(heads).size !== heads.length
    })
    expect(twice.map(([code]) => code)).toEqual([])
  })
})
