import { readStored, writeStored } from '../storage.js'

// The scope the operator chose: null is the operator's whole scope (the whole fleet, or every label of a scope
// of two labels or more), otherwise one label of it. Kept per operator in the browser; a stored value outside
// the operator's scope is never used.
const WHOLE = { kind: 'fleet' }
let allowed = { wholeFleet: false, wholeScope: false, labels: [] }
let storageKey = null
let current = null
const listeners = new Set()

const notify = () => listeners.forEach((fn) => fn())

function isAllowed(label) {
  return label === null ? allowed.wholeFleet || allowed.wholeScope : allowed.labels.some((l) => l.name === label)
}

function fallback() {
  if (allowed.wholeFleet || allowed.wholeScope) return null
  return allowed.labels.length ? allowed.labels[0].name : null
}

function readChoice() {
  const raw = storageKey && readStored(storageKey)
  if (!raw) return undefined
  try {
    const value = JSON.parse(raw)
    if (value && value.kind === 'fleet') return null
    if (value && value.kind === 'label' && typeof value.label === 'string') return value.label
  } catch {
    // a value written by something else reads as no choice
  }
  return undefined
}

/** Sets what the operator may choose (from the session) and restores the stored choice when it fits. */
export function configureScope({ username, wholeFleet, labels }) {
  const named = (labels || []).map((l) => (typeof l === 'string' ? { name: l } : l)).filter((l) => l && typeof l.name === 'string')
  // a limited operator of two labels or more may also choose all of them at once (scope null)
  allowed = { wholeFleet: !!wholeFleet, wholeScope: !wholeFleet && named.length >= 2, labels: named }
  storageKey = username ? `ucm-console-scope:${username}` : null
  const stored = readChoice()
  current = stored !== undefined && isAllowed(stored) ? stored : fallback()
  notify()
}

export function setScope(label) {
  const value = label ?? null
  if (!isAllowed(value)) return false
  current = value
  if (storageKey) writeStored(storageKey, JSON.stringify(value === null ? WHOLE : { kind: 'label', label: value }))
  notify()
  return true
}

/** The label sent as `scope` on API calls, or null for the operator's whole scope (the whole fleet when allowed). */
export function currentScope() {
  return current
}

export function scopeOptions() {
  return allowed
}

export function subscribeScope(fn) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}
