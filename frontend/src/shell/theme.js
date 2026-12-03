import { useSyncExternalStore } from 'react'
import { readStored, writeStored } from '../storage.js'

// UCM's families and modes, applied as data-theme / data-mode on <html> (tokens.css); System follows the
// browser, dark when it says nothing. The choice is kept in the browser and survives a reload.
export const FAMILIES = [
  { id: 'atelier', name: 'Atelier' },
  { id: 'aurore', name: 'Aurore' },
]
export const MODES = ['system', 'dark', 'light']
export const FAMILY_KEY = 'ucm-console-theme-family'
export const MODE_KEY = 'ucm-console-theme-mode'

const valid = (value, list) => (list.includes(value) ? value : null)
let family = valid(readStored(FAMILY_KEY), FAMILIES.map((f) => f.id)) || 'atelier'
let mode = valid(readStored(MODE_KEY), MODES) || 'system'
let snapshot = null
const listeners = new Set()

function systemMode() {
  try {
    return window.matchMedia('(prefers-color-scheme: dark)').matches === false ? 'light' : 'dark'
  } catch {
    return 'dark'
  }
}

export function resolvedMode() {
  return mode === 'system' ? systemMode() : mode
}

export function applyTheme() {
  const root = document.documentElement
  root.dataset.theme = family
  root.dataset.mode = resolvedMode()
}

function changed() {
  snapshot = null
  applyTheme()
  listeners.forEach((fn) => fn())
}

export function setFamily(value) {
  if (!FAMILIES.some((f) => f.id === value)) return
  family = value
  writeStored(FAMILY_KEY, value)
  changed()
}

export function setMode(value) {
  if (!MODES.includes(value)) return
  mode = value
  writeStored(MODE_KEY, value)
  changed()
}

function getSnapshot() {
  if (!snapshot) snapshot = { family, mode, resolved: resolvedMode() }
  return snapshot
}

function subscribe(fn) {
  listeners.add(fn)
  let query = null
  const onSystem = () => mode === 'system' && changed()
  try {
    query = window.matchMedia('(prefers-color-scheme: dark)')
    query.addEventListener('change', onSystem)
  } catch {
    query = null
  }
  return () => {
    listeners.delete(fn)
    query?.removeEventListener('change', onSystem)
  }
}

export function useTheme() {
  return useSyncExternalStore(subscribe, getSnapshot)
}
