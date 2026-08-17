import { useMemo } from 'react'
import { useT } from '../i18n'
import { useConnectionStore } from '../stores/connectionStore'
import { useServicesStore } from '../stores/servicesStore'
import { useAlertsStore } from '../stores/alertsStore'
import { useSettingsStore } from '../stores/settingsStore'
import { manualRefresh } from '../stores/app'
import { serviceDisplay } from '../utils/status'
import { fmtClockTime } from '../utils/format'
import { RefreshIndicator } from './RefreshIndicator'
import type { BadgeTone } from './StatusBadge'
import styles from './TopBar.module.css'

export function TopBar() {
  const t = useT()
  const { phase, lastDataAt, manualRefreshing, refreshing, health, notice } = useConnectionStore()
  const servicesData = useServicesStore((s) => s.data)
  const alerts = useAlertsStore((s) => s.data)
  const settings = useSettingsStore((s) => s.settings)

  const alertKeys = useMemo(
    () => new Set(alerts?.active.map((a) => `${a.provider}.${a.resource}`) ?? []),
    [alerts],
  )

  const overall = useMemo<{ tone: BadgeTone; label: string }>(() => {
    if (phase === 'disconnected') {
      return { tone: 'critical', label: t('topbar.overallDown') }
    }
    if (!servicesData) return { tone: 'neutral', label: t('topbar.checking') }
    const critical = servicesData.services.some(
      (s) => serviceDisplay(s, alertKeys).severity === 0,
    )
    const errorSvc = servicesData.services.some((s) => s.status === 'error')
    if (critical || errorSvc) return { tone: 'critical', label: t('topbar.overallCritical') }
    if ((alerts?.active.length ?? 0) > 0) return { tone: 'warning', label: t('topbar.overallWarning') }
    return { tone: 'ok', label: t('topbar.overallNormal') }
  }, [phase, servicesData, alerts, alertKeys, t])

  const interval = settings?.refresh_interval && settings.refresh_interval >= 15
    ? Math.round(settings.refresh_interval)
    : 60
  const backendBusy = health?.refresh?.busy === true

  return (
    <header className={styles.topbar}>
      <div className={styles.left}>
        <span className={`${styles.overall} ${styles[`tone-${overall.tone}`]}`}>
          <span className={styles.dot} />
          {overall.label}
        </span>
      </div>

      <div className={styles.right}>
        <span className={styles.meta}>
          {t('topbar.lastUpdated')}
          <strong className="mono-num">
            {lastDataAt ? fmtClockTime(lastDataAt) : t('topbar.never')}
          </strong>
        </span>
        <span className={styles.sep} aria-hidden />
        <span className={styles.meta}>
          {backendBusy ? (
            <RefreshIndicator active text={t('topbar.autoRefreshBusy')} />
          ) : (
            <RefreshIndicator active={false} text={t('topbar.autoRefreshOn', { s: interval })} />
          )}
        </span>
        <span className={styles.sep} aria-hidden />
        <button
          className="btn"
          onClick={() => void manualRefresh()}
          disabled={manualRefreshing || refreshing || phase !== 'connected'}
          title={t('topbar.refresh')}
        >
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M21 12a9 9 0 1 1-2.64-6.36" strokeLinecap="round" />
            <path d="M21 3v6h-6" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          {(manualRefreshing || refreshing) ? t('topbar.refreshing') : t('topbar.refresh')}
        </button>
      </div>

      {(phase === 'disconnected' && lastDataAt !== null) && (
        <div className={`${styles.banner} ${styles.bannerWarn}`}>
          {t('topbar.staleData', { time: fmtClockTime(lastDataAt) })}
        </div>
      )}
      {notice === 'conflict' && (
        <div className={`${styles.banner} ${styles.bannerInfo}`}>{t('err.CONFLICT')}</div>
      )}
    </header>
  )
}