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
  it('French says cluster and portée, and every language names the key preset as UCM does', () => {
    const flat = (obj, prefix = '') => Object.entries(obj).flatMap(([k, v]) => (v && typeof v === 'object' ? flat(v, `${prefix}${k}.`) : [[`${prefix}${k}`, v]]))
    const texts = (lang) => Object.entries(resources[lang]).flatMap(([ns, zone]) => flat(zone).map(([key, text]) => [`${ns}:${key}`, text.replace(/\{\{\w+\}\}/g, '')]))
    const fr = texts('fr')
    expect(fr.filter(([, text]) => /grappe|scope/i.test(text)).map(([key]) => key)).toEqual([])
    expect(i18n.getFixedT('fr')('instances:mode.single')).toBe('Nœud unique')
    expect(i18n.getFixedT('fr')('instances:nodes.single', { node: 'n1' })).toBe('Cette instance tourne sur un nœud unique : n1.')
    // the preset as UCM's own interface names it in the same language
    const PRESET = {
      en: 'Instance management (fleet console)', fr: 'Gestion d’instance (console de parc)', de: 'Instanzverwaltung (Flottenkonsole)',
      es: 'Gestión de instancia (consola de flota)', it: 'Gestione dell’istanza (console di flotta)', ja: 'インスタンス管理（フリートコンソール）',
      pt: 'Gestão da instância (consola de frota)', ru: 'Управление экземпляром (консоль парка)', uk: 'Керування екземпляром (консоль парку)',
      zh: '实例管理（集中控制台）',
    }
    for (const [lang, name] of Object.entries(PRESET)) {
      for (const key of ['enroll:add.howTo', 'enroll:add.howToNoAddress', 'overview:emptyText', 'instances:fleet.emptyText', 'enroll:diag.keyTooWide', 'enroll:diag.keyMissingScope']) {
        expect(i18n.getFixedT(lang)(key, { address: 'x' }), `${lang} ${key}`).toContain(name)
      }
    }
  })
})
