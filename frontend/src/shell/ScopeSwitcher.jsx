import { useEffect, useId, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import Icon from '../components/Icon.jsx'
import { useScope } from '../scope/index.js'

/** "Scope": whole fleet (when the operator may), the whole scope of two labels or more, or one of its labels. */
export default function ScopeSwitcher({ total = null }) {
  const { t } = useTranslation()
  const { scope, options, setScope } = useScope()
  const [open, setOpen] = useState(false)
  const box = useRef(null)
  const menuId = useId()

  useEffect(() => {
    if (!open) return undefined
    const away = (e) => box.current && !box.current.contains(e.target) && setOpen(false)
    const key = (e) => {
      if (e.key === 'Escape') {
        setOpen(false)
        box.current?.querySelector('button')?.focus()
      }
    }
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('mousedown', away)
      document.removeEventListener('keydown', key)
    }
  }, [open])

  if (!options.wholeFleet && !options.labels.length) return null
  const chosen = scope === null ? null : options.labels.find((l) => l.name === scope)
  const head = options.wholeFleet ? t('shell:wholeFleet') : options.wholeScope ? t('shell:wholeScope') : null
  const value = scope === null ? head : scope
  const count = scope === null ? total : (chosen?.instances ?? null)
  const choose = (label) => {
    setScope(label)
    setOpen(false)
  }

  return (
    <div className={`scope${open ? ' open' : ''}`} ref={box}>
      <button type="button" aria-expanded={open} aria-controls={menuId} onClick={() => setOpen((o) => !o)}>
        <span>
          <small>{t('shell:scope')}</small>
          <span className="v">{value}</span>
        </span>
        {count != null ? <span className="cnt num">{count}</span> : null}
        <Icon name="down" />
      </button>
      {open ? (
        <div className="scope-menu" id={menuId}>
          {head ? (
            <button type="button" className={scope === null ? 'on' : ''} aria-current={scope === null ? 'true' : undefined} onClick={() => choose(null)}>
              <span>{head}</span>
              {total != null ? <span className="muted num">{total}</span> : null}
            </button>
          ) : null}
          {options.labels.length ? <div className="sep">{t('shell:byLabel')}</div> : null}
          {options.labels.map((l) => (
            <button key={l.name} type="button" className={scope === l.name ? 'on' : ''} aria-current={scope === l.name ? 'true' : undefined} onClick={() => choose(l.name)}>
              <span>{l.name}</span>
              {l.instances != null ? <span className="muted num">{l.instances}</span> : null}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  )
}
