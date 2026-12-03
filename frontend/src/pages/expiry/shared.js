import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api/client.js'
import { useScope } from '../../scope/index.js'

// What the three fleet views share: a read of the chosen scope, and the server's verdicts as the interface's.

/** The server's verdict as the interface's: ok, watch, action and unread become ok, warn, bad and na. */
export const TONE = { ok: 'ok', watch: 'warn', action: 'bad', unread: 'na' }
export const toneOf = (verdict) => TONE[verdict] ?? 'na'

/**
 * GET `path` on the chosen scope, read again whenever the scope or `query` changes. An answer is kept with the
 * request it answers: one of a previous scope or query is never shown, the page says "loading" instead.
 */
export function useScopedGet(path, query) {
  const { scope } = useScope()
  const key = JSON.stringify([path, query ?? {}, scope])
  const [held, setHeld] = useState({ key: null, status: 'loading', data: null })
  const load = useCallback(() => {
    let live = true
    const [p, q] = JSON.parse(key)
    api.get(p, { query: q }).then(
      (data) => live && setHeld({ key, status: 'ready', data }),
      () => live && setHeld({ key, status: 'error', data: null }),
    )
    return () => {
      live = false
    }
  }, [key])
  useEffect(() => load(), [load])
  const state = held.key === key ? held : { key, status: 'loading', data: null }
  return [state, load]
}
