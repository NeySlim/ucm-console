import { Link } from 'react-router'
import { useTranslation } from 'react-i18next'
import PageHeader from './PageHeader.jsx'
import EmptyState from './EmptyState.jsx'

/** The one "not found" page: unknown route, object outside the scope, page of another role. */
export default function NotFound() {
  const { t } = useTranslation()
  return (
    <>
      <PageHeader title={t('common:notFound.title')} />
      <EmptyState actions={<Link className="btn" to="/overview">{t('common:notFound.back')}</Link>}>
        {t('common:notFound.lead')}
      </EmptyState>
    </>
  )
}
