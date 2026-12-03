import { lazy } from 'react'
import { Navigate, Route, Routes } from 'react-router'
import NotFound from './components/NotFound.jsx'
import { canReach } from './shell/access.js'
import { SessionProvider, useSession } from './shell/session.jsx'
import Shell from './shell/Shell.jsx'

// Every route of the MVP; each zone's page is pages/<zone>/index.jsx, owned by the zone's lot.
// A trailing /* lets a zone draw its own sub-routes without editing this file.
const Auth = lazy(() => import('./pages/auth/index.jsx'))
const Overview = lazy(() => import('./pages/overview/index.jsx'))
const Instances = lazy(() => import('./pages/instances/index.jsx'))
const Enroll = lazy(() => import('./pages/enroll/index.jsx'))
const Expiry = lazy(() => import('./pages/expiry/index.jsx'))
const Backups = lazy(() => import('./pages/backups/index.jsx'))
const Versions = lazy(() => import('./pages/versions/index.jsx'))
const Alerts = lazy(() => import('./pages/alerts/index.jsx'))
const Reports = lazy(() => import('./pages/reports/index.jsx'))
const Audit = lazy(() => import('./pages/audit/index.jsx'))
const Admin = lazy(() => import('./pages/admin/index.jsx'))
const Account = lazy(() => import('./pages/account/index.jsx'))

/** A page of another role is the common "not found", as an unknown route. */
function Reach({ page, children }) {
  const { operator } = useSession()
  return canReach(operator?.role, page) ? children : <NotFound />
}

const SHELL_ROUTES = [
  ['overview', 'overview', Overview],
  ['instances/add/*', 'enroll', Enroll],
  ['instances/*', 'instances', Instances],
  ['expiry/*', 'expiry', Expiry],
  ['backups/*', 'backups', Backups],
  ['versions/*', 'versions', Versions],
  ['alerts/*', 'alerts', Alerts],
  ['reports/*', 'reports', Reports],
  ['audit/*', 'audit', Audit],
  ['admin/*', 'admin', Admin],
  ['account/*', 'account', Account],
]

export default function AppRoutes() {
  return (
    <Routes>
      <Route path="/sign-in/*" element={<Auth />} />
      <Route
        element={
          <SessionProvider>
            <Shell />
          </SessionProvider>
        }
      >
        <Route index element={<Navigate to="/overview" replace />} />
        {SHELL_ROUTES.map(([path, page, Page]) => (
          <Route key={path} path={path} element={<Reach page={page}><Page /></Reach>} />
        ))}
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}
