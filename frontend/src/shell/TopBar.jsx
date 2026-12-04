import { useTranslation } from 'react-i18next'
import { agoText, useNow } from '../components/Ago.jsx'
import AccountMenu from './AccountMenu.jsx'
import MobileNav from './MobileNav.jsx'

const LED = { running: '', late: ' warn', stopped: ' bad' }

/** The top bar: the phone's "Menu", the freshness of what is shown, the account menu. */
export default function TopBar({ operator, collector, now, menuOpen, onToggleMenu }) {
  const { t } = useTranslation()
  const tick = useNow(5000)
  const counts = collector?.instances
  const at = collector?.last_round_at ? Date.parse(collector.last_round_at) : NaN
  const fresh = counts && Number.isFinite(counts.answering) && Number.isFinite(counts.total) && !Number.isNaN(at)
  return (
    <header className="top">
      <MobileNav open={menuOpen} onToggle={onToggleMenu} />
      {fresh ? (
        <div className="fresh" title={t('shell:freshTip')}>
          <span className={`led${LED[collector.state] ?? ''}`} aria-hidden="true" />
          <span>{t('shell:fresh', { count: counts.answering, n: counts.total, ago: agoText(t, ((now ?? tick) - at) / 1000) })}</span>
        </div>
      ) : (
        <div className="fresh" />
      )}
      <AccountMenu operator={operator} />
    </header>
  )
}
