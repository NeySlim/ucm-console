import { useEffect, useId, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import Icon from '../components/Icon.jsx'
import Logo from '../shell/Logo.jsx'
import { languages, setLanguage } from '../i18n/index.js'
import { FAMILIES, MODES, setFamily, setMode, useTheme } from '../shell/theme.js'
import '../styles/auth.css'

/* global __CONSOLE_VERSION__ */
const VERSION = typeof __CONSOLE_VERSION__ === 'string' ? __CONSOLE_VERSION__ : ''
const MODE_LABEL = { system: 'shell:modeSystem', dark: 'shell:modeDark', light: 'shell:modeLight' }

/** Theme and language before sign-in: the choices of the account menu, in a menu of their own. */
function Tools() {
  const { t, i18n } = useTranslation()
  const theme = useTheme()
  const [open, setOpen] = useState(false)
  const box = useRef(null)
  const menuId = useId()
  useEffect(() => {
    if (!open) return undefined
    const away = (e) => box.current && !box.current.contains(e.target) && setOpen(false)
    const key = (e) => e.key === 'Escape' && setOpen(false)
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
    <div className="auth-tools" ref={box}>
      <button type="button" className="iconbtn" aria-label={`${t('shell:theme')}, ${t('shell:language')}`} aria-expanded={open} aria-controls={menuId} onClick={() => setOpen((o) => !o)}>
        <Icon name="sliders" />
      </button>
      {open ? (
        <div className="menu" id={menuId}>
          <div className="sep" id={`${menuId}-family`}>{t('shell:themeFamily')}</div>
          <div className="choices" role="group" aria-labelledby={`${menuId}-family`}>
            {segmented(FAMILIES.map((f) => ({ id: f.id, label: f.name })), theme.family, setFamily)}
          </div>
          <div className="sep" id={`${menuId}-mode`}>{t('shell:mode')}</div>
          <div className="choices" role="group" aria-labelledby={`${menuId}-mode`}>
            {segmented(MODES.map((m) => ({ id: m, label: t(MODE_LABEL[m]) })), theme.mode, setMode)}
          </div>
          <div className="sep" id={`${menuId}-language`}>{t('shell:language')}</div>
          <div className="choices" role="group" aria-labelledby={`${menuId}-language`}>
            {segmented(languages.map((l) => ({ id: l.code, label: l.name })), i18n.resolvedLanguage, setLanguage, ' langs')}
          </div>
        </div>
      ) : null}
    </div>
  )
}

/** The card of every page before the console opens: brand, title, lead, content, the version below. */
export default function AuthFrame({ title, lead, children, wide = false }) {
  const { t } = useTranslation()
  useEffect(() => {
    document.title = t('shell:tabTitle', { page: title })
  }, [t, title])
  return (
    <div className="auth-page">
      <a className="skip" href="#auth-main">{t('shell:skip')}</a>
      <main className="auth" id="auth-main" tabIndex={-1}>
        <Tools />
        <section className={`auth-card${wide ? ' wide' : ''}`} aria-labelledby="auth-title">
          <div className="auth-brand">
            <Logo />
            <strong>{t('shell:brand')}</strong>
            <span>{t('shell:tag')}</span>
          </div>
          <h1 id="auth-title">{title}</h1>
          {lead ? <p className="auth-lead">{lead}</p> : null}
          {children}
        </section>
        <footer className="auth-foot">{t('auth:login.foot', { version: VERSION })}</footer>
      </main>
    </div>
  )
}
