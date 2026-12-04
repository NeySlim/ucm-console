// Answers of the report routes for the tests, shaped as the server's (backend/ucm_console/reports/routes.py).
import { NATURES } from './catalog.js'

const TITLES = {
  fleet_posture: 'Fleet posture',
  expiry_forecast: 'Expiry forecast',
  backup_evidence: 'Backup evidence',
  release_currency: 'Release currency',
  console_activity: 'Console activity',
}

/** GET /reports for `role`: console activity for a console administrator only, as the server decides. */
export function catalogueFor(role, { extra = [], defaultPeriod = '2026-11' } = {}) {
  const natures = NATURES.filter((n) => n !== 'console_activity' || role === 'console_admin')
  return {
    reports: [...natures, ...extra].map((nature) => ({ nature, title: TITLES[nature] ?? nature, description: '' })),
    formats: ['pdf', 'csv'],
    ...(defaultPeriod ? { default_period: defaultPeriod } : {}),
    language: 'en',
  }
}

const head = (instances, extra = []) => [
  { label: 'Scope', value: 'Label client:a' },
  { label: 'Period', value: '2026-11-01 to 2026-11-30' },
  { label: 'Instances', value: instances },
  { label: 'Produced by', value: 'Dana Martin' },
  { label: 'Produced on', value: '2026-12-03 09:00 UTC' },
  { label: 'Console version', value: '0.3.0' },
  ...extra,
]

const NONE_MEASURED = '0 of 60 instance-days (0 %); 0 not read, 60 without a measure'
const section = (key, title, columns, rows, truncated = false) => ({ key, title, columns, note: null, rows, truncated })

/** A preview of `nature` over two instances in November 2026 (30 days); `instances` 0 is a scope without one. */
export function previewOf(nature, { instances = 2, noMeasure = false } = {}) {
  const two = instances > 0
  const views = {
    fleet_posture: () => ({
      header: head(instances, [
        { label: 'Availability over the month', value: two ? '99 % over 51 of 60 instance-days' : 'Not measured' },
        { label: 'Authorities', value: `${two ? 3 : 0} active, on ${instances} of ${instances} instances read` },
        { label: 'Nearest authority expiry', value: two ? '2027-07-01 on Client A, recovery site' : 'No authority read' },
        { label: 'Days with a backup within objective', value: !two ? 'Not measured' : noMeasure ? NONE_MEASURED : '51 of 60 instance-days (85 %); 1 not read, 2 without a measure' },
        { label: 'Days on the current release', value: !two ? 'Not measured' : noMeasure ? NONE_MEASURED : '40 of 60 instance-days (66 %); 3 not read, 5 without a measure' },
      ]),
      sections: [
        section('posture', 'Posture at the end of the period',
          ['Instance', 'Address', 'Labels', 'Days measured', 'Availability', 'Expiry', 'Backup', 'Version', 'Compliance', 'Console link', 'Availability over the month'],
          two ? [['Client A', 'https://a.example', 'client:a', noMeasure ? 0 : 30, 'In order', 'In order', 'In order', 'In order', 'In order', 'In order', '100 %'],
            ['Client A, recovery site', 'https://dr.example', 'client:a', noMeasure ? 0 : 21, 'To watch', 'In order', 'In order', 'In order', 'In order', 'In order', '97 %']] : []),
        section('changes', 'Changes since October 2026', ['Instance', 'Dimension', 'Was', 'Is', 'Change'],
          two && !noMeasure ? [['Client A, recovery site', 'Backup', 'In order', 'To watch', 'Worse']] : []),
      ],
    }),
    expiry_forecast: () => ({
      header: head(instances, [{ label: 'Forecast window', value: 'From 2026-12-03 to 2027-12-03' }]),
      sections: [
        section('months', 'Expiries by month', ['Month', 'Expiries'], [['Already expired', 1], ['2026-12', 1], ['2027-07', 2]]),
        section('expiries', 'Expiries within 12 months', ['Instance', 'What expires', 'Expires on', 'Days left', 'Renewal', 'Basis'], two ? [
          ['Client A, recovery site', 'Console API key', '2026-11-28', -5, 'By hand, with a new key made on the instance', ''],
          ['Client A', 'Console API key', '2026-12-12', 9, 'By hand, with a new key made on the instance', ''],
          ['Client A, recovery site', 'CA', '2027-07-01', 210, 'On the instance', 'Read at the last poll'],
          ['Client A', 'CA', '2027-07-20', 229, 'On the instance', 'Read at the last poll'],
        ] : []),
      ],
    }),
    backup_evidence: () => ({
      header: head(instances, [{ label: 'Backup objective applied', value: '168 h by default' }]),
      sections: [
        section('summary', 'Summary by instance',
          ['Instance', 'Objective (h)', 'Worst age of the newest archive (h)', 'Days within objective', 'Days outside objective', 'Days not read', 'Days without measure'],
          two ? [['Client A', 168, 30, noMeasure ? 0 : 21, noMeasure ? 0 : 6, noMeasure ? 0 : 1, noMeasure ? 30 : 2],
            ['Client A, recovery site', 168, 12, noMeasure ? 0 : 30, 0, 0, noMeasure ? 30 : 0]] : []),
        section('days', 'Day by day', ['Instance', 'Day', 'Age (h)', 'Objective (h)', 'Status'], [], true),
      ],
    }),
    release_currency: () => ({
      header: head(instances),
      sections: [
        section('currency', 'Days on the current version',
          ['Instance', 'Version', 'Days current', 'Days behind', 'Days not read', 'Days without measure', 'Behind since'],
          two ? [['Client A', '3.5', noMeasure ? 0 : 30, 0, 0, noMeasure ? 30 : 0, null],
            ['Client A, recovery site', '3.4', noMeasure ? 0 : 10, noMeasure ? 0 : 12, noMeasure ? 0 : 3, noMeasure ? 30 : 5, '2026-11-19']] : []),
      ],
    }),
    console_activity: () => ({
      header: head(instances, [{ label: 'Audit chain check', value: 'Verified, no fault found' }, { label: 'Entries verified', value: 412 }]),
      sections: [
        section('operators', 'By operator', ['Operator', 'Role', 'Entries', 'Failed or refused'], [['admin', 'console_admin', 40, 2], ['fleet_operator', 'fleet_operator', 4, 1]]),
        section('actions', 'By action', ['Action', 'Result', 'Entries', 'First', 'Last'], [['sign_in', 'ok', 30, '2026-11-02 08:00', '2026-11-30 17:00']]),
      ],
    }),
  }
  return { nature, title: TITLES[nature], description: '', language: 'en', formats: ['pdf', 'csv'], ...views[nature]() }
}

/**
 * A fetch for the reports page: `catalogue`, `preview(nature, query)` and `generate(call)` answer
 * ([status, body, headers], body as JSON or bytes). Calls are kept: { method, path, query, body, headers }.
 */
export function reportsFetch({ catalogue, preview = (n) => [200, { data: previewOf(n) }], generate }) {
  const calls = []
  const fetch = async (url, init = {}) => {
    const u = new URL(String(url), 'http://console.test')
    const call = {
      method: init.method || 'GET',
      path: decodeURIComponent(u.pathname.replace(/^\/api\/v1/, '')),
      query: Object.fromEntries(u.searchParams),
      body: init.body ? JSON.parse(init.body) : undefined,
      headers: init.headers || {},
    }
    calls.push(call)
    let answer = [404, { error: { code: 'not_found', message: 'Not found.' } }]
    const found = /^\/reports\/([a-z_]+)(\/preview)?$/.exec(call.path)
    if (call.path === '/reports') answer = [200, { data: catalogue }]
    else if (found && found[2]) answer = await preview(found[1], call.query)
    else if (found && call.method === 'POST' && generate) answer = await generate(call)
    const [status, body, headers = {}] = answer
    if (ArrayBuffer.isView(body)) return new Response(body, { status, headers })
    return new Response(body == null ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } })
  }
  return { fetch, calls, previews: () => calls.filter((c) => c.path.endsWith('/preview')) }
}
