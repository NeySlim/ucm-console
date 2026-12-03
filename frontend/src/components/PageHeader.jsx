import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'

/** The page's heading, lead and actions; also names the browser tab "{page} · UCM Console". */
export default function PageHeader({ title, lead, actions, crumb }) {
  const { t } = useTranslation()
  useEffect(() => {
    document.title = t('shell:tabTitle', { page: title })
  }, [t, title])
  return (
    <div className="head">
      <div>
        {crumb ? <div className="crumb">{crumb}</div> : null}
        <h1>{title}</h1>
        {lead ? <p>{lead}</p> : null}
      </div>
      {actions ? <div className="acts">{actions}</div> : null}
    </div>
  )
}
