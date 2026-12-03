import { useTranslation } from 'react-i18next'
import Icon from '../components/Icon.jsx'

/** At phone width the rail is a drawer: this "Menu" button of the top bar opens and closes it. */
export default function MobileNav({ open, onToggle }) {
  const { t } = useTranslation()
  return (
    <>
      <button type="button" className="iconbtn burger" aria-label={t('shell:menu')} aria-expanded={open} aria-controls="rail" onClick={(e) => {
        e.stopPropagation()
        onToggle()
      }}>
        <Icon name="menu" />
      </button>
      <span className="mbrand" aria-hidden="true">
        {t('shell:brand')} <span className="tag">{t('shell:tag')}</span>
      </span>
    </>
  )
}
