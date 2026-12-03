// Who reaches which page: the rail and the routes read this one table, the server refuses the rest.
const ADMIN_ONLY = new Set(['audit', 'admin', 'enroll'])

export function canReach(role, page) {
  return !ADMIN_ONLY.has(page) || role === 'console_admin'
}
