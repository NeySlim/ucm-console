/** A moment as "2 Dec, 23:40" in the interface's language; `at` is epoch seconds or ISO 8601 text. */
export function formatWhen(at, language) {
  if (at === null || at === undefined || at === '') return ''
  const date = typeof at === 'number' ? new Date(at * 1000) : new Date(at)
  if (Number.isNaN(date.getTime())) return String(at)
  return new Intl.DateTimeFormat(language || 'en', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }).format(date)
}
