import { inNetwork, listKeeps } from './cidr.js'

describe('access list arithmetic', () => {
  it('reads IPv4 and IPv6 ranges as the server does', () => {
    expect(inNetwork('192.0.2.10', '192.0.2.0/24')).toBe(true)
    expect(inNetwork('192.0.2.10', '192.0.2.5/24')).toBe(true)
    expect(inNetwork('192.0.3.10', '192.0.2.0/24')).toBe(false)
    expect(inNetwork('192.0.2.10', '192.0.2.10')).toBe(true)
    expect(inNetwork('2001:db8::1', '2001:db8::/32')).toBe(true)
    expect(inNetwork('2001:db9::1', '2001:db8::/32')).toBe(false)
    expect(inNetwork('::ffff:192.0.2.1', '::ffff:192.0.2.0/120')).toBe(true)
    expect(inNetwork('192.0.2.10', '2001:db8::/32')).toBe(false)
    expect(inNetwork('192.0.2.10', 'not a network')).toBeNull()
    expect(inNetwork('192.0.2.10', '192.0.2.0/33')).toBeNull()
  })

  it('keeps the caller unless every network parses and none holds the address', () => {
    expect(listKeeps('192.0.2.10', [])).toBe(true)
    expect(listKeeps('192.0.2.10', ['198.51.100.0/24'])).toBe(false)
    expect(listKeeps('192.0.2.10', ['198.51.100.0/24', '192.0.2.0/28'])).toBe(true)
    // an entry the server will refuse anyway does not hide the save button
    expect(listKeeps('192.0.2.10', ['198.51.100.0/24', 'typo'])).toBe(true)
    expect(listKeeps(null, ['198.51.100.0/24'])).toBe(true)
  })
})
