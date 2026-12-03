import { createElement, useEffect, useState, useSyncExternalStore } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api/client.js'
import { useScope } from '../scope/index.js'
import { REFRESH_MS } from './collector.jsx'
import { registerCounter } from './counters.js'

// The rail's count of the alerts still open (not acknowledged) on the chosen scope, as GET /alerts/count gives it;
// read again with the collector's period, when the scope changes, and when the alerts page changes one.
let generation = 0
const listeners = new Set()
const subscribe = (listener) => {
  listeners.add(listener)
  return () => listeners.delete(listener)
}
const current = () => generation

/** Asks the rail to read its count again (the alerts page calls it after reading or acknowledging). */
export function refreshAlertsCount() {
  generation += 1
  for (const listener of listeners) listener()
}

export function AlertsCount() {
  const { t } = useTranslation()
  const { scope } = useScope()
  const round = useSyncExternalStore(subscribe, current)
  // a count is kept with the scope it was read for: none of another scope is ever shown
  const [held, setHeld] = useState(() => ({ scope, total: 0 }))
  useEffect(() => {
    let live = true
    const keep = (total) => live && setHeld((h) => (h.scope === scope && h.total === total ? h : { scope, total }))
    const read = () =>
      api.get('/alerts/count').then(
        (data) => keep(Number.isInteger(data?.total) && data.total > 0 ? data.total : 0),
        () => keep(0),
      )
    read()
    const id = setInterval(read, REFRESH_MS)
    return () => {
      live = false
      clearInterval(id)
    }
  }, [scope, round])
  const total = held.scope === scope ? held.total : 0
  if (!total) return null
  // the badge counts the open alerts not acknowledged; the filter "Open · N" counts every live one
  const label = t('alerts:count', { count: total })
  return createElement('span', { className: 'cnt', 'data-count': total, title: label, 'aria-label': label }, String(total))
}

registerCounter('alerts', AlertsCount)
