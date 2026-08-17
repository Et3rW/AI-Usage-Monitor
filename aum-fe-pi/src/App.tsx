import { lazy, Suspense, useEffect } from 'react'
import { HashRouter, Navigate, Route, Routes } from 'react-router-dom'
import { I18nProvider } from './i18n'
import { Layout } from './components/Layout'
import { OverviewPage } from './pages/OverviewPage'
import { ServicesPage } from './pages/ServicesPage'
import { ServiceDetailPage } from './pages/ServiceDetailPage'
import { AlertsPage } from './pages/AlertsPage'
import { SettingsPage } from './pages/SettingsPage'
import { HelpPage } from './pages/HelpPage'
import { LoadingSkeleton } from './components/LoadingSkeleton'
import { bootstrap, checkHealth, stopPolling } from './stores/app'
import { useSettingsStore } from './stores/settingsStore'
import { useConnectionStore } from './stores/connectionStore'

// Charts (recharts) are heavy — load on demand.
const StatisticsPage = lazy(() => import('./pages/StatisticsPage'))

/** Applies light/dark/system theme to the document. */
function ThemeController() {
  const theme = useSettingsStore((s) => s.settings?.theme)
  useEffect(() => {
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const apply = () => {
      const resolved = theme === 'system' ? (mq.matches ? 'dark' : 'light') : (theme ?? 'light')
      document.documentElement.dataset.theme = resolved
    }
    apply()
    if (theme === 'system') {
      mq.addEventListener('change', apply)
      return () => mq.removeEventListener('change', apply)
    }
  }, [theme])
  return null
}

export default function App() {
  useEffect(() => {
    void bootstrap()
    // When the backend is down, keep probing so the app recovers automatically.
    const retry = setInterval(() => {
      if (useConnectionStore.getState().phase === 'disconnected') void checkHealth()
    }, 15_000)
    return () => {
      clearInterval(retry)
      stopPolling()
    }
  }, [])

  return (
    <I18nProvider>
      <ThemeController />
      <HashRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<OverviewPage />} />
            <Route path="/services" element={<ServicesPage />} />
            <Route path="/services/:provider/:accountId" element={<ServiceDetailPage />} />
            <Route
              path="/statistics"
              element={
                <Suspense fallback={<LoadingSkeleton count={2} />}>
                  <StatisticsPage />
                </Suspense>
              }
            />
            <Route path="/alerts" element={<AlertsPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/help" element={<HelpPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </HashRouter>
    </I18nProvider>
  )
}