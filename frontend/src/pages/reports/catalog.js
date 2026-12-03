// The reports the interface knows, in the mockup's order; the server's catalogue decides which are offered.
export const NATURES = ['fleet_posture', 'expiry_forecast', 'backup_evidence', 'release_currency', 'console_activity']

export const TITLE = {
  fleet_posture: 'reports:nature.fleet_posture.title',
  expiry_forecast: 'reports:nature.expiry_forecast.title',
  backup_evidence: 'reports:nature.backup_evidence.title',
  release_currency: 'reports:nature.release_currency.title',
  console_activity: 'reports:nature.console_activity.title',
}

export const DESCRIPTION = {
  fleet_posture: 'reports:nature.fleet_posture.description',
  expiry_forecast: 'reports:nature.expiry_forecast.description',
  backup_evidence: 'reports:nature.backup_evidence.description',
  release_currency: 'reports:nature.release_currency.description',
  console_activity: 'reports:nature.console_activity.description',
}

export const PREVIEW_TITLE = {
  fleet_posture: 'reports:nature.fleet_posture.preview',
  expiry_forecast: 'reports:nature.expiry_forecast.preview',
  backup_evidence: 'reports:nature.backup_evidence.preview',
  release_currency: 'reports:nature.release_currency.preview',
  console_activity: 'reports:nature.console_activity.preview',
}

export const FORMATS = ['pdf', 'csv']

/** The natures of the server's catalogue that the interface knows, in the interface's order. */
export function offered(catalogue) {
  const listed = new Set((catalogue?.reports ?? []).map((r) => r?.nature))
  return NATURES.filter((n) => listed.has(n))
}
