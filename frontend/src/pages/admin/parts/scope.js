export const EMPTY_SCOPE = { kind: 'labels', values: [] }

/** A scope that names nothing: refused by the server (`scope_empty`), so said before sending. */
export const scopeIsEmpty = (scope) => scope.kind !== 'all' && scope.values.length === 0
