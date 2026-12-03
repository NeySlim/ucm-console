import { ApiError } from '../../../api/client.js'

// The words of each refusal code of the administration routes: the server's own message is never shown
const REFUSALS = {
  last_admin: 'admin:ops.lastAdmin',
  cannot_disable_self: 'admin:ops.selfDisable',
  scope_empty: 'admin:opc.scopeEmpty',
  username_taken: 'admin:opc.usernameTaken',
  invalid_scope: 'admin:err.invalidScope',
  invalid_operator: 'admin:err.invalidOperator',
  invalid_label: 'admin:err.invalidLabel',
  label_exists: 'admin:err.labelExists',
  invalid_setting: 'admin:err.invalidSetting',
  unknown_setting: 'admin:err.unknownSetting',
  not_found: 'admin:err.notFound',
  changed: 'admin:err.changed',
  forbidden: 'admin:err.forbidden',
}

/** A refusal in the interface's language; a code without words is named, an unanswered request is said as such. */
export function refusalText(t, error) {
  if (!(error instanceof ApiError)) return t('common:loadError')
  const key = REFUSALS[error.code]
  return key ? t(key) : t('admin:err.other', { code: String(error.code).slice(0, 40) })
}
