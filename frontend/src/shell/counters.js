// Counters shown beside a rail entry. A lot adds `src/shell/<name>Count.jsx`, which calls
// registerCounter(entryId, Component); the rail renders that component (a `.cnt` badge, or nothing).
function registry() {
  if (!registry.map) registry.map = new Map()
  return registry.map
}

export function registerCounter(entryId, Component) {
  registry().set(entryId, Component)
}

export function counterFor(entryId) {
  return registry().get(entryId) || null
}

import.meta.glob('./*Count.{js,jsx}', { eager: true })
