import { readStored, writeStored } from '../storage.js'

// The scope the operator chose: null is the whole fleet, otherwise one label of the operator's scope.
// Kept per operator in the browser; a stored value outside the operator's scope is never used.
const WHOLE = { kind: 'fleet' }
let allowed = { wholeFleet: false, labels: [] }
let storageKey = null
let current = null
const listeners = new Set()

const notify = () => listeners.forEach((fn) => fn())

function isAllowed(label) {
  return label === null ? allowed.wholeFleet : allowed.labels.some((l) => l.name === label)
}

function fallback() {
  if (allowed.wholeFleet) return null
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
  allowed = {
    wholeFleet: !!wholeFleet,
    labels: (labels || []).map((l) => (typeof l === 'string' ? { name: l } : l)).filter((l) => l && typeof l.name === 'string'),
  }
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

/** The label sent as `scope` on API calls, or null for the whole fleet. */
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
