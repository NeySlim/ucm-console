import { createContext, useContext, useEffect, useState } from 'react'
import { api } from '../api/client.js'
import { useScope } from '../scope/index.js'

/*
 * The collector's state, the one source of the rail foot and the top bar's freshness, read from
 * GET /api/v1/collector (scoped): { state: running|late|stopped, last_round_at, period_seconds,
 * instances: { answering, total } }. Read again every REFRESH_MS and when the scope changes.
 */
export const REFRESH_MS = 30000
export const CollectorContext = createContext(null)

export function CollectorProvider({ children }) {
  const { scope } = useScope()
  const [data, setData] = useState(null)
  useEffect(() => {
    let live = true
    const read = () =>
      api
        .get('/collector')
        .then((d) => live && setData(d && typeof d === 'object' ? d : null))
        .catch(() => live && setData(null))
    read()
    const id = setInterval(read, REFRESH_MS)
    return () => {
      live = false
      clearInterval(id)
    }
  }, [scope])
  return <CollectorContext.Provider value={data}>{children}</CollectorContext.Provider>
}

export function useCollector() {
  return useContext(CollectorContext)
}
