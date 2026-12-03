/** A moment as "2 Dec, 23:40" in the interface's language, on a 24-hour clock; `at` is epoch seconds or ISO 8601 text. */
export function formatWhen(at, language) {
  if (at === null || at === undefined || at === '') return ''
  const date = typeof at === 'number' ? new Date(at * 1000) : new Date(at)
  if (Number.isNaN(date.getTime())) return String(at)
  return new Intl.DateTimeFormat(!language || language === 'en' ? 'en-GB' : language, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(date)
}
