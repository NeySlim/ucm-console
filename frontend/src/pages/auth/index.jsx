import { useTranslation } from 'react-i18next'
import PageHeader from '../../components/PageHeader.jsx'

// Placeholder of the shell lot: the lot that owns this zone replaces it
export default function Auth() {
  const { t } = useTranslation()
  return <PageHeader title={t('common:page.signIn')} />
}
