// The browser's storage may be missing or throw (private browsing, blocked cookies, full quota):
// every read and write goes through here and degrades to "nothing stored".
export function readStored(key) {
  try {
    const value = window.localStorage.getItem(key)
    return typeof value === 'string' ? value : null
  } catch {
    return null
  }
}

export function writeStored(key, value) {
  try {
    if (value == null) window.localStorage.removeItem(key)
    else window.localStorage.setItem(key, value)
    return true
  } catch {
    return false
  }
}
