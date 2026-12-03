import { Suspense, useCallback, useEffect, useState } from 'react'
import { Outlet } from 'react-router'
import { useTranslation } from 'react-i18next'
import EmptyState from '../components/EmptyState.jsx'
import { CollectorProvider, useCollector } from './collector.jsx'
import { useSession } from './session.jsx'
import Rail from './Rail.jsx'
import TopBar from './TopBar.jsx'

/* global __CONSOLE_VERSION__ */
const VERSION = typeof __CONSOLE_VERSION__ === 'string' ? __CONSOLE_VERSION__ : ''

function Frame({ session }) {
  const { t } = useTranslation()
  const collector = useCollector()
  const [menuOpen, setMenuOpen] = useState(false)
  const closeMenu = useCallback(() => setMenuOpen(false), [])

  useEffect(() => {
    if (!menuOpen) return undefined
    const away = (e) => !e.target.closest?.('#rail') && setMenuOpen(false)
    const key = (e) => e.key === 'Escape' && setMenuOpen(false)
    document.addEventListener('click', away)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('click', away)
      document.removeEventListener('keydown', key)
    }
  }, [menuOpen])

  return (
    <>
      <a className="skip" href="#view">{t('shell:skip')}</a>
      <div className="app">
        <Rail role={session.operator.role} open={menuOpen} onNavigate={closeMenu} collector={collector} version={VERSION} scopeTotal={session.scope.instances} />
        <div className="main">
          <TopBar operator={session.operator} collector={collector} menuOpen={menuOpen} onToggleMenu={() => setMenuOpen((o) => !o)} />
          <main id="view" tabIndex={-1}>
            <Suspense fallback={<EmptyState>{t('common:loading')}</EmptyState>}>
              <Outlet />
            </Suspense>
          </main>
        </div>
      </div>
    </>
  )
}

/** The frame of every page once signed in; nothing of it shows before the session is known. */
export default function Shell() {
  const { t } = useTranslation()
  const session = useSession()
  if (session.status === 'ready') {
    return (
      <CollectorProvider>
        <Frame session={session} />
      </CollectorProvider>
    )
  }
  if (session.status === 'error') return <EmptyState role="alert">{t('common:loadError')}</EmptyState>
  return <EmptyState>{t('common:loading')}</EmptyState>
}
