// The measure lines of a preview, computed from the preview's own tables: the server builds them as it builds the
// file, so a line holds the figure the file holds. A sum over a table the preview cut short is not given.

// the head every report writes first: scope, period, instances, author, produced on, console version
const HEAD = { period: 1, instances: 2, version: 5 }
const ISO_DAY = /\d{4}-\d{2}-\d{2}/g
const DAY = 86400000

const sectionOf = (view, key) => (view?.sections ?? []).find((s) => s?.key === key) ?? null
const headValue = (view, index) => view?.header?.[index]?.value ?? null
const isCount = (v) => typeof v === 'number' && Number.isFinite(v)

/** The number of instances the report covers, as its head writes it. */
export function instancesOf(view) {
  const n = headValue(view, HEAD.instances)
  return isCount(n) ? n : null
}

/** The console version the head writes. */
export const versionOf = (view) => headValue(view, HEAD.version)

/** The days of the period, from its first and last dates in the head (ISO in every language). */
export function daysOf(view) {
  const found = String(headValue(view, HEAD.period) ?? '').match(ISO_DAY)
  if (!found || found.length < 2) return null
  const [first, last] = found.map((d) => Date.parse(`${d}T00:00:00Z`))
  return Number.isFinite(first) && Number.isFinite(last) && last >= first ? Math.round((last - first) / DAY) + 1 : null
}

/** The sum of column `index` over a whole table; null when the preview holds part of it or a cell is not a count. */
function total(section, index) {
  if (!section || section.truncated || !Array.isArray(section.rows)) return null
  let sum = 0
  for (const row of section.rows) {
    const v = row?.[index]
    if (!isCount(v)) return null
    sum += v
  }
  return sum
}

const fraction = (part, whole) => (part === null || whole === null ? null : { part, whole })
const columnName = (section, index) => section?.columns?.[index] ?? ''
const sumOf = (...values) => (values.some((v) => v === null) ? null : values.reduce((a, b) => a + b, 0))

// fleet posture's own head, written by the server after the six shared lines: availability, authorities, nearest
// end, then the days with a backup within objective and on the current release, counted as their own reports count
const POSTURE_HEAD = ['availability', 'authorities', 'nearestAuthority', 'backupInObjective', 'currentRelease']
const OWN_LABEL = new Set(['backupInObjective', 'currentRelease'])

function postureHead(view, t) {
  return POSTURE_HEAD.map((key, i) => {
    const h = view?.header?.[6 + i]
    const value = h?.value ?? null
    // the file writes the date and the instance; the preview shows the date alone
    const day = key === 'nearestAuthority' && typeof value === 'string' ? value.match(ISO_DAY) : null
    const label = OWN_LABEL.has(key) ? t(`reports:measure.${key}`) : String(h?.label ?? '')
    return { key, label, value: day ? { date: day[0] } : value }
  })
}

function fleetPosture(view, t) {
  const posture = sectionOf(view, 'posture')
  const changes = sectionOf(view, 'changes')
  const n = instancesOf(view)
  const days = daysOf(view)
  const whole = n === null || days === null ? null : n * days
  const measured = total(posture, 3)
  return [
    ...postureHead(view, t),
    { key: 'measured', label: columnName(posture, 3), value: fraction(measured, whole) },
    { key: 'noMeasure', label: t('reports:measure.withoutMeasure'), value: measured === null || whole === null ? null : whole - measured },
    { key: 'changes', label: changes?.title ?? '', value: changes && !changes.truncated ? (changes.rows ?? []).length : null },
  ]
}

function expiryForecast(view, t) {
  const months = sectionOf(view, 'months')
  const expiries = sectionOf(view, 'expiries')
  // the authority lines are the ones with a basis (read at the last poll, or last known); rows are soonest first
  const rows = Array.isArray(expiries?.rows) ? expiries.rows : []
  const authority = rows.find((r) => typeof r?.[5] === 'string' && r[5] !== '')
  const nearest = authority ? { date: String(authority[2]) } : expiries && !expiries.truncated ? null : undefined
  const expired = months?.rows?.[0]
  // the file's table of expiries lists the past ones too: its count is every month row, expired first
  const listed = months && !months.truncated ? total(months, 1) : null
  return [
    { key: 'nearestAuthority', label: t('reports:measure.nearestAuthority'), value: nearest ?? null },
    { key: 'expired', label: String(expired?.[0] ?? ''), value: isCount(expired?.[1]) ? expired[1] : null },
    { key: 'listed', label: expiries?.title ?? '', value: listed },
  ]
}

function dayCounts(section, from) {
  const counts = [0, 1, 2, 3].map((i) => total(section, from + i))
  return { counts, whole: sumOf(...counts) }
}

function backupEvidence(view, t) {
  const summary = sectionOf(view, 'summary')
  const { counts: [inside, outside, unread, none], whole } = dayCounts(summary, 3)
  const objective = view?.header?.[6]
  return [
    ...(objective ? [{ key: 'objective', label: String(objective.label ?? ''), value: String(objective.value ?? '') }] : []),
    { key: 'inObjective', label: t('reports:measure.backupInObjective'), value: fraction(inside, whole) },
    { key: 'outside', label: columnName(summary, 4), value: outside },
    { key: 'unread', label: columnName(summary, 5), value: unread },
    { key: 'noMeasure', label: t('reports:measure.withoutMeasure'), value: none },
  ]
}

function releaseCurrency(view, t) {
  const currency = sectionOf(view, 'currency')
  const { counts: [current, behind, unread, none], whole } = dayCounts(currency, 2)
  return [
    { key: 'current', label: t('reports:measure.currentRelease'), value: fraction(current, whole) },
    { key: 'behind', label: columnName(currency, 3), value: behind },
    { key: 'unread', label: columnName(currency, 4), value: unread },
    { key: 'noMeasure', label: t('reports:measure.withoutMeasure'), value: none },
  ]
}

function consoleActivity(view) {
  const operators = sectionOf(view, 'operators')
  // the chain's check and the rank verified, as the server wrote them in the head
  const head = (view?.header ?? []).slice(6, 8).map((h, i) => ({ key: i ? 'chainRank' : 'chain', label: String(h?.label ?? ''), value: h?.value ?? null }))
  return [
    ...head,
    { key: 'entries', label: columnName(operators, 2), value: total(operators, 2) },
    { key: 'notOk', label: columnName(operators, 3), value: total(operators, 3) },
  ]
}

const BUILD = {
  fleet_posture: fleetPosture,
  expiry_forecast: expiryForecast,
  backup_evidence: backupEvidence,
  release_currency: releaseCurrency,
  console_activity: consoleActivity,
}

/** The measure lines of `view` (a preview of GET /reports/<nature>/preview): `{ key, label, value }`. */
export function measuresOf(view, t) {
  const build = Object.hasOwn(BUILD, String(view?.nature)) ? BUILD[view.nature] : null
  return build ? build(view, t) : []
}
