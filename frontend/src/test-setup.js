import '@testing-library/jest-dom/vitest'
import i18n from './i18n/index.js'

beforeEach(async () => {
  if (typeof window !== 'undefined') window.localStorage.clear()
  await i18n.changeLanguage('en')
})
