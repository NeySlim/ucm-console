// The period of a report is a calendar month, `YYYY-MM`, from 2000-01 to the month under way.
export const FIRST_MONTH = '2000-01'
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

/** Every month that may be asked, newest first: the month under way back to 2000-01. */
export function months(defaultMonth) {
  const out = []
  let at = next(parse(defaultMonth))
  while (label(at) >= FIRST_MONTH) {
    out.push(label(at))
    at = before(at)
  }
  return out
}

/** `asked` when it is a month that may be asked, else the default. */
export function chosenPeriod(asked, defaultMonth) {
  const found = parse(asked)
  if (!found) return defaultMonth
  const value = label(found)
  return value >= FIRST_MONTH && value <= label(next(parse(defaultMonth))) ? value : defaultMonth
}

/** "November 2026", "novembre 2026": the month in the interface's language. */
export function monthName(value, language) {
  const { year, month } = parse(value)
  return new Intl.DateTimeFormat(language || 'en', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(Date.UTC(year, month - 1, 1)))
}
