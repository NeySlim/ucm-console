// The server's audit actions (backend audit_sink.ACTIONS, docs/API.md "Audit actions") and the words of
// those the interface names, including the actions later versions add; any other code is shown as written.
export const ACTIONS = [
  'sign_in', 'sign_in_failed', 'unknown_account', 'password_accepted', 'sign_out', 'step_up_failed',
  'password_changed', 'second_factor_enrolled', 'backup_codes_renewed', 'sessions_closed',
  'operator_created', 'operator_updated', 'operator_password_reset', 'operator_second_factor_reset', 'operator_unlocked',
  'scope_changed', 'out_of_scope', 'settings_changed', 'key_rotated', 'audit_verified', 'audit_exported',
  'instance_added', 'instance_edited', 'instance_removed', 'tls_trusted', 'identity_accepted', 'key_replaced',
  'inventory_exported', 'label_created', 'label_renamed', 'label_deleted',
]

const LABELS = {
  sign_in: 'audit:audit.signIn',
  sign_in_failed: 'audit:audit.signInFailed',
  unknown_account: 'audit:audit.unknownAccount',
  instance_added: 'audit:audit.instanceAdded',
  instance_removed: 'audit:audit.instanceRemoved',
  instance_edited: 'audit:audit.instanceEdited',
  tls_trusted: 'audit:audit.tlsTrusted',
  operator_created: 'audit:audit.operatorCreated',
  scope_changed: 'audit:audit.scopeChanged',
  out_of_scope: 'audit:audit.outOfScope',
  settings_changed: 'audit:audit.settingsChanged',
  objective_changed: 'audit:audit.objectiveChanged',
  alert_acknowledged: 'audit:audit.alertAcknowledged',
  report_generated: 'audit:audit.reportGenerated',
  polled_on_request: 'audit:audit.polledOnRequest',
}

/** The words of an action, or null when the interface has none (the code is then shown). */
export function actionLabel(t, action, details) {
  const key = LABELS[action]
  if (!key) return null
  const name = details && typeof details === 'object' ? String(details.report ?? details.name ?? '') : ''
  return t(key, { name })
}
