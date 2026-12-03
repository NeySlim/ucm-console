import { safeNext } from './flow.js'

describe('safeNext', () => {
  it('keeps a path of this console', () => {
    expect(safeNext('/instances?label=prod')).toBe('/instances?label=prod')
  })

  it('refuses what leaves the console or loops on the sign-in', () => {
    for (const next of [undefined, 'https://evil.test', '//evil.test', '/\\evil.test', '/', '/sign-in', '/sign-in?x=1']) {
      expect(safeNext(next)).toBe('/overview')
    }
  })

  it('refuses control characters and blanks, which a browser drops from a URL', () => {
    for (const next of ['/\t/evil.test', '/\n/evil.test', '/\r/evil.test', '/\r\n/evil.test', '/ /evil.test', '/a\u0000b', '/a\u007fb', '/a b']) {
      expect(safeNext(next)).toBe('/overview')
    }
  })
})
