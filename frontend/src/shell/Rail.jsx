import { Fragment } from 'react'
import { Link, NavLink } from 'react-router'
import { useTranslation } from 'react-i18next'
import Icon from '../components/Icon.jsx'
import { canReach } from './access.js'
import { counterFor } from './counters.js'
import { NAV } from './nav.js'
import ScopeSwitcher from './ScopeSwitcher.jsx'
import RailFoot from './RailFoot.jsx'
import Logo from './Logo.jsx'

/** The vertical rail: brand, scope, navigation by group (entries of another role are not rendered), foot. */
export default function Rail({ role, open = false, onNavigate, collector, now, version, scopeTotal = null }) {
  const { t } = useTranslation()
  const groups = NAV.map((g) => ({ ...g, entries: g.entries.filter((e) => canReach(role, e.id)) })).filter((g) => g.entries.length)
  return (
    <aside className={`rail${open ? ' open' : ''}`} id="rail">
      <Link className="brand" to="/overview" aria-label={t('shell:product')} onClick={onNavigate}>
        <Logo />
        <b>{t('shell:brand')}</b>
        <span className="tag">{t('shell:tag')}</span>
      </Link>
      <ScopeSwitcher total={scopeTotal} />
      <nav className="nav" aria-label={t('shell:mainNav')}>
        {groups.map((g) => (
          <Fragment key={g.group ?? 'end'}>
            {g.group ? <h3>{t(g.group)}</h3> : <h3 aria-hidden="true">&nbsp;</h3>}
            {g.entries.map((e) => {
              const Counter = counterFor(e.id)
              return (
                <NavLink key={e.id} to={e.to} className={({ isActive }) => (isActive ? 'on' : '')} onClick={onNavigate}>
                  <Icon name={e.icon} />
                  {t(e.label)}
                  {Counter ? <Counter /> : null}
                </NavLink>
              )
            })}
          </Fragment>
        ))}
      </nav>
      <RailFoot collector={collector} now={now} version={version} />
    </aside>
  )
}
