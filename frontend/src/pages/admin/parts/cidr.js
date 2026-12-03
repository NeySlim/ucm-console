// Address and network arithmetic for the access list's guard: an address in a CIDR range, IPv4 or IPv6.

function v4(text) {
  const parts = text.split('.')
  if (parts.length !== 4 || parts.some((p) => !/^\d{1,3}$/.test(p) || Number(p) > 255)) return null
  return parts.reduce((acc, p) => (acc << 8n) + BigInt(Number(p)), 0n)
}

function v6(text) {
  let s = text.toLowerCase()
  const dotted = s.match(/^(.*:)(\d+\.\d+\.\d+\.\d+)$/)
  if (dotted) {
    const n = v4(dotted[2])
    if (n === null) return null
    s = `${dotted[1]}${((n >> 16n) & 0xffffn).toString(16)}:${(n & 0xffffn).toString(16)}`
  }
  const halves = s.split('::')
  if (halves.length > 2) return null
  const head = halves[0] ? halves[0].split(':') : []
  const rest = halves.length === 2 && halves[1] ? halves[1].split(':') : []
  const missing = 8 - head.length - rest.length
  if (halves.length === 2 ? missing < 1 : missing !== 0) return null
  const words = [...head, ...Array(missing).fill('0'), ...rest]
  if (!words.every((w) => /^[0-9a-f]{1,4}$/.test(w))) return null
  return words.reduce((acc, w) => (acc << 16n) + BigInt(parseInt(w, 16)), 0n)
}

/** `{ family, value }` of an address, or null. */
export function parseAddress(text) {
  const s = String(text || '').trim()
  if (s.includes(':')) {
    const value = v6(s)
    return value === null ? null : { family: 6, value }
  }
  const value = v4(s)
  return value === null ? null : { family: 4, value }
}

/** True when `address` is inside `network` ("192.0.2.0/24", "2001:db8::/32" or one address); null when either does not parse. */
export function inNetwork(address, network) {
  const addr = parseAddress(address)
  const [base, bits] = String(network || '').trim().split('/')
  const net = parseAddress(base)
  if (!addr || !net) return null
  const width = net.family === 4 ? 32 : 128
  const prefix = bits === undefined ? width : /^\d{1,3}$/.test(bits) ? Number(bits) : NaN
  if (!(prefix >= 0 && prefix <= width)) return null
  if (addr.family !== net.family) return false
  const shift = BigInt(width - prefix)
  return addr.value >> shift === net.value >> shift
}

/** False only when every network parses and none holds `address`; an empty list holds every address. */
export function listKeeps(address, networks) {
  if (!address || !networks.length) return true
  let unreadable = false
  for (const n of networks) {
    const inside = inNetwork(address, n)
    if (inside) return true
    if (inside === null) unreadable = true
  }
  return unreadable
}
