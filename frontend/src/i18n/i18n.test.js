import i18n, { detectLanguage, languages, setLanguage } from './index.js'

describe('i18n', () => {
  it('falls back to English', async () => {
    expect(detectLanguage(['de-DE', 'ko'])).toBe('en')
    expect(detectLanguage([])).toBe('en')
    expect(detectLanguage(['fr-CA', 'en'])).toBe('fr')
    await i18n.changeLanguage('de')
    expect(i18n.t('shell:nav.overview')).toBe('Overview')
    await i18n.changeLanguage('fr')
    expect(i18n.t('shell:nav.overview')).toBe('Vue d’ensemble')
    // a key no French file has yet reads in English
    i18n.addResource('en', 'shell', 'probeOnlyInEnglish', 'English only')
    expect(i18n.t('shell:probeOnlyInEnglish')).toBe('English only')
    expect(languages.map((l) => l.code)).toEqual(['en', 'fr'])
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
})
