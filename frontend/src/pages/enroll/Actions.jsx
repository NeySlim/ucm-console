import { Link } from 'react-router'
import { useTranslation } from 'react-i18next'
import Icon from '../../components/Icon.jsx'
import { canReach } from '../../shell/access.js'
import { useSession } from '../../shell/session.jsx'

/** The entry of the add wizard, for the roles that may add an instance only. */
export function AddEntry() {
  const { t } = useTranslation()
  const { operator } = useSession()
  if (!canReach(operator?.role, 'enroll')) return null
  return (
    <Link className="btn pri" to="/instances/add">
      <Icon name="plus" />
      {t('enroll:add.title')}
    </Link>
  )
}
