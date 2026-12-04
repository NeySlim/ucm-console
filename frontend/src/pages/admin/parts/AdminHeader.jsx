import { useEffect, useState } from 'react'
import { NavLink } from 'react-router'
import { useTranslation } from 'react-i18next'
import { api } from '../../../api/client.js'
import PageHeader from '../../../components/PageHeader.jsx'
import { listSections } from '../sections/registry.js'

// the tabs that carry a count (ecrans.md 4.11), and how many their list holds
const COUNTED = {
  operators: ['/operators', (data) => (Array.isArray(data) ? data.length : null)],
  labels: ['/labels', (data) => (Array.isArray(data?.labels) ? data.labels.length : null)],
}

/**
 * The heading of a section: Administration, the section's actions, then one tab per registered section.
 * `counts` ({ operators, labels }): what the section holds (null while it loads); the header reads the others itself.
 */
export default function AdminHeader({ actions, counts = {} }) {
  const { t } = useTranslation()
  const [read, setRead] = useState({})
  const known = Object.keys(counts).sort().join(',')
  useEffect(() => {
    let live = true
    const given = new Set(known ? known.split(',') : [])
    for (const [id, [path, count]] of Object.entries(COUNTED)) {
      if (given.has(id)) continue
      api.get(path, { scope: false }).then(
        (data) => live && setRead((r) => ({ ...r, [id]: count(data) })),
        () => {},
      )
    }
    return () => {
      live = false
    }
  }, [known])
  return (
    <>
      <PageHeader title={t('admin:admin.title')} actions={actions} />
      <nav className="ui-tabs-list admin-tabs" aria-label={t('admin:admin.sections')}>
        {listSections().map((s) => {
          const n = counts[s.id] ?? read[s.id]
          return (
            <NavLink key={s.id} className="ui-tab" to={`/admin/${s.id}`}>
              {t(s.title)}
              {Number.isInteger(n) ? <>{' '}<span className="cnt">{n}</span></> : null}
            </NavLink>
          )
        })}
      </nav>
    </>
  )
}
