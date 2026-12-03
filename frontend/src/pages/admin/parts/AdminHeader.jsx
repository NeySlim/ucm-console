import { NavLink } from 'react-router'
import { useTranslation } from 'react-i18next'
import PageHeader from '../../../components/PageHeader.jsx'
import { listSections } from '../sections/registry.js'

/** The heading of a section: Administration, the section's actions, then one tab per registered section. */
export default function AdminHeader({ actions }) {
  const { t } = useTranslation()
  return (
    <>
      <PageHeader title={t('admin:admin.title')} actions={actions} />
      <nav className="ui-tabs-list admin-tabs" aria-label={t('admin:admin.sections')}>
        {listSections().map((s) => (
          <NavLink key={s.id} className="ui-tab" to={`/admin/${s.id}`}>
            {t(s.title)}
          </NavLink>
        ))}
      </nav>
    </>
  )
}
