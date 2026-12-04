// The period of a report is a calendar month, `YYYY-MM`: the month under way and the 13 months the daily
// aggregates keep before it (the server accepts older ones, where they hold no measure). Console activity reads
// the audit log, which is never purged: every month the server takes, from its first one.
export const MONTHS_KEPT = 13
const FIRST_MONTH = { year: 2000, month: 1 }
const UNBOUNDED = new Set(['console_activity'])
const MONTH = /^(\d{4})-(0[1-9]|1[0-2])$/

const parse = (value) => {
  const found = MONTH.exec(typeof value === 'string' ? value : '')
  return found ? { year: Number(found[1]), month: Number(found[2]) } : null
}
const label = ({ year, month }) => `${String(year).padStart(4, '0')}-${String(month).padStart(2, '0')}`
const next = ({ year, month }) => (month === 12 ? { year: year + 1, month: 1 } : { year, month: month + 1 })
const before = ({ year, month }) => (month === 1 ? { year: year - 1, month: 12 } : { year, month: month - 1 })

/** The month before the one under way at `now`, by the UTC calendar (the server's rule). */
export function previousMonth(now = new Date()) {
  return label(before({ year: now.getUTCFullYear(), month: now.getUTCMonth() + 1 }))
}

/** The default period: the server's (previous calendar month on the console's clock), else the browser's. */
export function defaultPeriod(catalogue, now) {
  return parse(catalogue?.default_period) ? catalogue.default_period : previousMonth(now)
}

const earlier = (a, b) => a.year < b.year || (a.year === b.year && a.month < b.month)

/** Every month that may be asked of `nature`, newest first: the month under way and the 13 kept before it. */
export function months(defaultMonth, nature) {
  const out = []
  let at = next(parse(defaultMonth))
  const unbounded = UNBOUNDED.has(nature)
  for (let i = 0; unbounded ? !earlier(at, FIRST_MONTH) : i <= MONTHS_KEPT; i += 1) {
    out.push(label(at))
    at = before(at)
  }
  return out
}

/** `asked` when it is a month that may be asked of `nature`, else the default. */
export function chosenPeriod(asked, defaultMonth, nature) {
  const found = parse(asked)
  return found && months(defaultMonth, nature).includes(label(found)) ? label(found) : defaultMonth
}

/** "November 2026", "novembre 2026": the month in the interface's language. */
export function monthName(value, language) {
  const { year, month } = parse(value)
  return new Intl.DateTimeFormat(language || 'en', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(Date.UTC(year, month - 1, 1)))
}
