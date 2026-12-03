import { useEffect, useState } from 'react'
import { api } from '../../api/client.js'

/** A SHA-256 as the instance shows it in Settings, HTTPS: upper-case pairs joined by colons, all 32 of them. */
export function formatFingerprint(hex) {
  const clean = String(hex || '').replace(/[^0-9a-f]/gi, '').toUpperCase()
  return clean.match(/.{1,2}/g)?.join(':') ?? ''
}

// UCM's label form (inventory/labels.py): key:value or one word, lower case, at most 64 characters
const PART = '[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?'
const LABEL = new RegExp(`^${PART}(?::${PART})?$`)

/** The labels typed, separated by commas: `{ labels, invalid }`, `invalid` true when one has not the form. */
export function parseLabels(text) {
  const labels = [...new Set(String(text || '').split(',').map((s) => s.trim().toLowerCase()).filter(Boolean))]
  return { labels, invalid: labels.some((l) => l.length > 64 || !LABEL.test(l)) }
}

/** The host of an https address, which names the instance when no name is given. */
export function hostOf(url) {
  try {
    return new URL(url).host
  } catch {
    return ''
  }
}

export const isHttps = (url) => /^https:\/\//i.test(String(url || '').trim())

export function formatDate(value, lang) {
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return ''
  return new Intl.DateTimeFormat(lang, { dateStyle: 'medium' }).format(d)
}

// The setting of the console's own address as instances see it, until then the address the browser used
export const CONSOLE_ADDRESS_SETTING = 'console.address'

/** The console's address to restrict keys to: the setting when an administrator gave it, else the page's host. */
export function useConsoleAddress() {
  const [address, setAddress] = useState(() => (typeof window === 'undefined' ? '' : window.location.hostname))
  useEffect(() => {
    let live = true
    api.get('/settings', { scope: false }).then(
      (all) => {
        const value = all && typeof all === 'object' ? all[CONSOLE_ADDRESS_SETTING] : null
        if (live && typeof value === 'string' && value.trim()) setAddress(value.trim())
      },
      () => {},
    )
    return () => {
      live = false
    }
  }, [])
  return address
}
