import { TITLE as REPORT_TITLE } from '../reports/catalog.js'

// The server's audit actions (backend audit_sink.ACTIONS, docs/API.md "Audit actions") and the words of
// those the interface names, including the actions later versions add; any other code is shown as written.
export const ACTIONS = [
  'sign_in', 'sign_in_failed', 'unknown_account', 'password_accepted', 'sign_out', 'step_up_failed',
  'password_changed', 'second_factor_enrolled', 'backup_codes_renewed', 'sessions_closed',
  'operator_created', 'operator_updated', 'operator_password_reset', 'operator_second_factor_reset', 'operator_unlocked',
  'scope_changed', 'out_of_scope', 'settings_changed', 'key_rotated', 'audit_verified', 'audit_exported',
  'instance_added', 'instance_edited', 'instance_removed', 'tls_trusted', 'identity_accepted', 'key_replaced',
  'inventory_exported', 'label_created', 'label_renamed', 'label_deleted', 'poll_requested',
  'objectives_changed', 'alert_acknowledged', 'report_generated',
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
  objectives_changed: 'audit:audit.objectiveChanged',
  alert_acknowledged: 'audit:audit.alertAcknowledged',
  report_generated: 'audit:audit.reportGenerated',
  poll_requested: 'audit:audit.polledOnRequest',
  password_accepted: 'audit:audit.passwordAccepted',
  sign_out: 'audit:audit.signOut',
  step_up_failed: 'audit:audit.stepUpFailed',
  password_changed: 'audit:audit.passwordChanged',
  second_factor_enrolled: 'audit:audit.secondFactorEnrolled',
  backup_codes_renewed: 'audit:audit.backupCodesRenewed',
  sessions_closed: 'audit:audit.sessionsClosed',
  operator_updated: 'audit:audit.operatorUpdated',
  operator_password_reset: 'audit:audit.operatorPasswordReset',
  operator_second_factor_reset: 'audit:audit.operatorSecondFactorReset',
  operator_unlocked: 'audit:audit.operatorUnlocked',
  key_rotated: 'audit:audit.keyRotated',
  audit_verified: 'audit:audit.auditVerified',
  audit_exported: 'audit:audit.auditExported',
  identity_accepted: 'audit:audit.identityAccepted',
  key_replaced: 'audit:audit.keyReplaced',
  inventory_exported: 'audit:audit.inventoryExported',
  label_created: 'audit:audit.labelCreated',
  label_renamed: 'audit:audit.labelRenamed',
  label_deleted: 'audit:audit.labelDeleted',
}

/** The words of an action, or null when the interface has none (the code is then shown). */
export function actionLabel(t, action, details) {
  const key = LABELS[action]
  if (!key) return null
  const known = details && typeof details === 'object' ? details : {}
  // a report is named by its nature (reports zone); any other name is shown as written
  const name = Object.hasOwn(REPORT_TITLE, String(known.nature)) ? t(REPORT_TITLE[known.nature]) : String(known.report ?? known.name ?? known.nature ?? '')
  // no report named (the action filter, an entry without details): the action alone, never empty quotes
  if (action === 'report_generated' && !name) return t('audit:audit.reportGeneratedAny')
  return t(key, { name })
}
