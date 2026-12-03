import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import Icon from './Icon.jsx'

const ToastContext = createContext(() => {})

/** Short messages after an action: announced politely, dismissed by hand or after `duration` ms. */
export function ToastProvider({ children, duration = 6000 }) {
  const { t } = useTranslation()
  const [items, setItems] = useState([])
  const next = useRef(0)
  const timers = useRef(new Map())

  const dismiss = useCallback((id) => {
    clearTimeout(timers.current.get(id))
    timers.current.delete(id)
    setItems((list) => list.filter((x) => x.id !== id))
  }, [])

  const toast = useCallback(
    ({ text, tone = 'ok' }) => {
      next.current += 1
      const id = next.current
      setItems((list) => [...list, { id, text, tone }])
      timers.current.set(id, setTimeout(() => dismiss(id), duration))
      return id
    },
    [dismiss, duration],
  )

  useEffect(() => {
    const pending = timers.current
    return () => pending.forEach((timer) => clearTimeout(timer))
  }, [])

  const value = useMemo(() => toast, [toast])
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((x) => (
          <div key={x.id} className={`toast t-${x.tone}`}>
            <span>{x.text}</span>
            <button type="button" className="iconbtn" aria-label={t('common:dismiss')} onClick={() => dismiss(x.id)}>
              <Icon name="x" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast() {
  return useContext(ToastContext)
}
