import { useNavigate } from 'react-router'
import { useTranslation } from 'react-i18next'
import PageHeader from '../../components/PageHeader.jsx'
import AddInstance from './Wizard.jsx'

/** /instances/add: the add wizard over the instances page; closing it goes back to the fleet. */
export default function Enroll() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  return (
    <>
      <PageHeader title={t('shell:nav.instances')} />
      <AddInstance onClose={() => navigate('/instances')} />
    </>
  )
}
