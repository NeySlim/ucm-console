import { useTranslation } from 'react-i18next'
import PageHeader from '../../components/PageHeader.jsx'

// Placeholder of the shell lot: the lot that owns this zone replaces it
export default function Overview() {
  const { t } = useTranslation()
  return <PageHeader title={t('shell:nav.overview')} />
}
