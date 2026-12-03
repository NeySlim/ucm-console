/** The mockup's objective: hours under two days or not whole days, whole days beyond. */
export function hoursText(t, hours) {
  if (hours < 48 || hours % 24) return t('posture:backups.hours', { n: hours })
  return t('posture:backups.days', { n: hours / 24 })
}
