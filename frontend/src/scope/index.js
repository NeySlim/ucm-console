import { useSyncExternalStore } from 'react'
import { currentScope, scopeOptions, setScope, subscribeScope } from './store.js'

export { configureScope, currentScope, setScope } from './store.js'

/** The chosen scope (null: the operator's whole scope), what the operator may choose, and the setter. */
export function useScope() {
  const scope = useSyncExternalStore(subscribeScope, currentScope)
  const options = useSyncExternalStore(subscribeScope, scopeOptions)
  return { scope, options, setScope }
}
