import { useEffect, useId, useRef, useState } from 'react'
import { Link } from 'react-router'
import { useTranslation } from 'react-i18next'
import Icon from '../components/Icon.jsx'
import { api } from '../api/client.js'
import { languages, setLanguage } from '../i18n/index.js'
import { FAMILIES, MODES, setFamily, setMode, useTheme } from './theme.js'

const ROLE = {
  console_admin: 'common:role.console_admin',
  fleet_operator: 'common:role.fleet_operator',
  fleet_viewer: 'common:role.fleet_viewer',
}
const MODE_LABEL = { system: 'shell:modeSystem', dark: 'shell:modeDark', light: 'shell:modeLight' }

export function initials(name) {
  const words = String(name || '').trim().split(/\s+/).filter(Boolean)
  return (words.length > 1 ? words[0][0] + words[words.length - 1][0] : (words[0] || '?').slice(0, 2)).toUpperCase()
}

/** Closes the session, then replaces this page in the history: Back does not return to it. */
export async function signOut() {
  try {
    await api.post('/auth/logout', undefined, { scope: false, signInOn401: false })
  } finally {
    window.location.replace('/sign-in?reason=signed-out')
  }
}

/** The avatar's menu: theme family, mode, language, my account, sign out. */
export default function AccountMenu({ operator }) {
  const { t, i18n } = useTranslation()
  const theme = useTheme()
  const [open, setOpen] = useState(false)
  const box = useRef(null)
  const menuId = useId()
  const roleName = ROLE[operator?.role] ? t(ROLE[operator.role]) : operator?.role || ''
  const name = operator?.name || operator?.username || ''
  const familyName = FAMILIES.find((f) => f.id === theme.family)?.name

  useEffect(() => {
    if (!open) return undefined
    const away = (e) => box.current && !box.current.contains(e.target) && setOpen(false)
    const key = (e) => {
      if (e.key === 'Escape') {
        setOpen(false)
        box.current?.querySelector('.avatar')?.focus()
      }
    }
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('mousedown', away)
      document.removeEventListener('keydown', key)
    }
  }, [open])

  const segmented = (items, current, pick, extra = '') => (
    <div className={`ui-segmented${extra}`}>
      {items.map((it) => (
        <button key={it.id} type="button" aria-pressed={current === it.id} onClick={() => pick(it.id)}>
          {it.label}
        </button>
      ))}
    </div>
  )

  return (
    <div className="account" ref={box}>
      <button type="button" className="avatar" aria-label={t('shell:account', { name, role: roleName })} title={`${name}, ${roleName}`} aria-expanded={open} aria-controls={menuId} onClick={() => setOpen((o) => !o)}>
        {initials(name)}
      </button>
      {open ? (
        <div className="menu" id={menuId}>
          <div className="who">
            <b>{name}</b>
            <span>{roleName}</span>
          </div>
          <div role="group" aria-label={t('shell:theme')} title={t('shell:themeLabel', { family: familyName, mode: t(MODE_LABEL[theme.mode]) })}>
            <div className="sep" id={`${menuId}-family`}>{t('shell:themeFamily')}</div>
            <div className="choices" role="group" aria-labelledby={`${menuId}-family`}>
              {segmented(FAMILIES.map((f) => ({ id: f.id, label: f.name })), theme.family, setFamily)}
            </div>
            <div className="sep" id={`${menuId}-mode`}>{t('shell:mode')}</div>
            <div className="choices" role="group" aria-labelledby={`${menuId}-mode`}>
              {segmented(MODES.map((m) => ({ id: m, label: t(MODE_LABEL[m]) })), theme.mode, setMode)}
            </div>
          </div>
          <div className="sep" id={`${menuId}-language`}>{t('shell:language')}</div>
          <div className="choices" role="group" aria-labelledby={`${menuId}-language`}>
            {segmented(languages.map((l) => ({ id: l.code, label: l.name })), i18n.resolvedLanguage, setLanguage, ' langs')}
          </div>
          <hr />
          <Link className="item" to="/account" onClick={() => setOpen(false)}>
            <Icon name="user" />
            {t('shell:myAccount')}
          </Link>
          <button type="button" className="item" onClick={signOut}>
            <Icon name="out" />
            {t('shell:signOut')}
          </button>
        </div>
      ) : null}
    </div>
  )
}
