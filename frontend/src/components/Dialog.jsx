import { useEffect, useId, useRef } from 'react'
import { createPortal } from 'react-dom'
import { useTranslation } from 'react-i18next'
import Icon from './Icon.jsx'

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])'

/** A modal dialog: Escape and the close button call onClose, focus stays inside and returns on close. */
export default function Dialog({ open, title, onClose, actions, children }) {
  const { t } = useTranslation()
  const titleId = useId()
  const box = useRef(null)
  const close = useRef(onClose)
  useEffect(() => {
    close.current = onClose
  })

  useEffect(() => {
    if (!open) return undefined
    const before = document.activeElement
    const node = box.current
    const first = node?.querySelector(FOCUSABLE)
    ;(first || node)?.focus()
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        close.current?.()
      } else if (e.key === 'Tab' && node) {
        const items = [...node.querySelectorAll(FOCUSABLE)]
        if (!items.length) return
        const last = items[items.length - 1]
        if (e.shiftKey && document.activeElement === items[0]) {
          e.preventDefault()
          last.focus()
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault()
          items[0].focus()
        }
      }
    }
    document.addEventListener('keydown', onKey, true)
    return () => {
      document.removeEventListener('keydown', onKey, true)
      if (before && typeof before.focus === 'function') before.focus()
    }
  }, [open])

  if (!open) return null
  return createPortal(
    <div className="dlg-scrim" onMouseDown={(e) => e.target === e.currentTarget && onClose?.()}>
      <div className="dlg" role="dialog" aria-modal="true" aria-labelledby={titleId} ref={box} tabIndex={-1}>
        <header>
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="iconbtn" aria-label={t('common:close')} onClick={() => onClose?.()}>
            <Icon name="x" />
          </button>
        </header>
        <div className="body">{children}</div>
        {actions ? <footer>{actions}</footer> : null}
      </div>
    </div>,
    document.body,
  )
}
