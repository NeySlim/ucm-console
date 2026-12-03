import { Link, Route, Routes, useParams } from 'react-router'
import { useTranslation } from 'react-i18next'
import NotFound from '../../components/NotFound.jsx'
import PageHeader from '../../components/PageHeader.jsx'
import { findSection, listSections } from './sections/registry.js'
import '../../styles/auth.css'
import '../../styles/admin.css'

// each section file registers itself on import; a new section is a new file, nothing here changes
import.meta.glob(['./sections/*.jsx', '!./sections/*.test.jsx'], { eager: true })

/** Administration: the home page's tiles, one per registered section, and each section at /admin/<id>. */
export default function Admin() {
  return (
    <Routes>
      <Route index element={<AdminHome />} />
      <Route path=":section/*" element={<Section />} />
    </Routes>
  )
}

function AdminHome() {
  const { t } = useTranslation()
  return (
    <>
      <PageHeader title={t('admin:admin.title')} lead={t('admin:admin.lead')} />
      <nav aria-label={t('admin:admin.sections')}>
        <ul className="rcards admin-tiles">
          {listSections().map((s) => (
            <li key={s.id}>
              <Link className="rcard" to={`/admin/${s.id}`}>
                <b>{t(s.title)}</b>
                <p>{t(s.text)}</p>
              </Link>
            </li>
          ))}
        </ul>
      </nav>
    </>
  )
}

function Section() {
  const { section } = useParams()
  const found = findSection(section)
  if (!found) return <NotFound />
  const Page = found.Component
  return <Page />
}
