import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

/** "12 s ago", "5 min ago", then the mockup's hour scale; null is "never". */
export function agoText(t, seconds) {
  if (seconds == null || Number.isNaN(seconds)) return t('common:time.never')
  const s = Math.max(0, Math.floor(seconds))
  if (s < 60) return t('common:time.secondsAgo', { s })
  if (s < 3600) return t('common:time.minutesAgo', { m: Math.floor(s / 60) })
  return hoursAgoText(t, s / 3600)
}

/** The mockup's ago(h): under one hour, hours up to two days, then days. */
export function hoursAgoText(t, hours) {
  if (hours == null || Number.isNaN(hours)) return t('common:time.never')
  if (hours < 1) return t('common:time.underHour')
  if (hours < 48) return t('common:time.hoursAgo', { h: Math.floor(hours) })
  return t('common:time.daysAgo', { d: Math.round(hours / 24) })
}

/** The mockup's days(d): "today", else "in {d} d". */
export function inDaysText(t, days) {
  return days < 1 ? t('common:time.today') : t('common:time.inDays', { d: Math.floor(days) })
}

/** The current time, refreshed every `interval` milliseconds. */
export function useNow(interval = 5000) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), interval)
    return () => clearInterval(id)
  }, [interval])
  return now
}

/** How long ago `at` (ISO date or milliseconds) was; `precision` "seconds" or the mockup's "hours". */
export default function Ago({ at, now, precision = 'seconds' }) {
  const { t, i18n } = useTranslation()
  const tick = useNow(precision === 'hours' ? 60000 : 5000)
  const when = at == null ? null : new Date(at)
  const valid = when && !Number.isNaN(when.getTime())
  const seconds = valid ? ((now ?? tick) - when.getTime()) / 1000 : null
  const text = precision === 'hours' ? hoursAgoText(t, seconds == null ? null : seconds / 3600) : agoText(t, seconds)
  if (!valid) return <span>{text}</span>
  return (
    <time dateTime={when.toISOString()} title={when.toLocaleString(i18n.resolvedLanguage || 'en')}>
      {text}
    </time>
  )
}
