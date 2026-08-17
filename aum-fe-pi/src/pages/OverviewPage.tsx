import { useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { useT } from '../i18n'
import { API_BASE } from '../api/client'
import { useConnectionStore } from '../stores/connectionStore'
import { useServicesStore } from '../stores/servicesStore'
import { useStatisticsStore } from '../stores/statisticsStore'
import { useAlertsStore } from '../stores/alertsStore'
import { useSettingsStore } from '../stores/settingsStore'
import { useOverviewStore } from '../stores/overviewStore'
import { checkHealth, refreshData } from '../stores/app'
import { serviceDisplay, displayNameOf } from '../utils/status'
import { filterConnectedServices, applyHiddenModels, selectableProviders } from '../utils/overviewFilter'
import { fmtNum, fmtAmount } from '../utils/format'
import { MetricCard } from '../components/MetricCard'
import { ServiceCard } from '../components/ServiceCard'
import { EmptyState } from '../components/EmptyState'
import { ErrorState } from '../components/ErrorState'
import { LoadingSkeleton } from '../components/LoadingSkeleton'
import type { ServiceInfo } from '../models/types'
import styles from './OverviewPage.module.css'

export function OverviewPage() {
  const t = useT()
  const navigate = useNavigate()
  const { phase, lastDataAt } = useConnectionStore()
  const servicesData = useServicesStore((s) => s.data)
  const servicesLoading = useServicesStore((s) => s.loading)
  const stats = useStatisticsStore((s) => s.data)
  const alerts = useAlertsStore((s) => s.data)
  const settings = useSettingsStore((s) => s.settings)
  const metas = useSettingsStore((s) => s.metas)
  const hiddenModels = useOverviewStore((s) => s.hiddenModels)
  const setHidden = useOverviewStore((s) => s.setHidden)
  const showAllModels = useOverviewStore((s) => s.showAll)

  const thresholds = settings?.thresholds ?? {}
  const displayMode = settings?.display_mode ?? 'bar'
  const alertKeys = useMemo(
    () => new Set(alerts?.active.map((a) => `${a.provider}.${a.resource}`) ?? []),
    [alerts],
  )

  const services = servicesData?.services ?? []

  // Models that actually have a connected (configured) account. Providers with
  // no account never make it onto the main panel.
  const connected = useMemo(
    () => filterConnectedServices(services, settings?.accounts),
    [services, settings],
  )

  // The model selector lists one entry per connected provider, in the
  // settings account order (same order used for sorting).
  const modelProviders = useMemo(
    () => selectableProviders(settings?.accounts),
    [settings],
  )

  // Danger-first ordering, stable within each tier (preserves settings account order).
  // User-hidden models are dropped here, so only the selection is displayed.
  const ordered = useMemo(() => {
    const order = new Map<string, number>()
    settings?.accounts.forEach((a, i) => order.set(a.provider, i))
    const tier = (s: ServiceInfo) => serviceDisplay(s, alertKeys).severity
    return applyHiddenModels(connected, hiddenModels).sort((a, b) => {
      const d = tier(a) - tier(b)
      if (d !== 0) return d
      const ai = order.get(a.provider) ?? 999
      const bi = order.get(b.provider) ?? 999
      return ai - bi
    })
  }, [connected, hiddenModels, thresholds, alertKeys, settings])

  const connectedEnabledCount = connected.filter((s) => s.enabled).length
  const hasData = connected.some((s) => s.enabled && s.records.length > 0)
  const visibleEnabledCount = ordered.filter((s) => s.enabled).length
  const allShown = hiddenModels.length === 0

  const worst = stats?.usage?.worst_remaining_percent
  const lowest = stats?.usage?.lowest_balance
  const worstName = worst
    ? `${displayNameOf(worst.provider, worst.account_id, undefined, metas)} · ${worst.resource}`
    : null
  const lowestName = lowest
    ? displayNameOf(lowest.provider, lowest.account_id, undefined, metas)
    : null

  const retry = () => {
    void checkHealth().then(() => {
      if (useConnectionStore.getState().phase === 'connected') void refreshData()
    })
  }

  // ---- Empty / error / loading states ----
  if (phase === 'disconnected' && !lastDataAt) {
    return (
      <div className="page">
        <ErrorState
          title={t('overview.disconnected.title')}
          message={t('overview.disconnected.hint', { addr: API_BASE })}
          actions={
            <button className="btn btn-primary" onClick={retry}>
              {t('overview.disconnected.retry')}
            </button>
          }
        />
      </div>
    )
  }

  if (servicesLoading && !servicesData) {
    return (
      <div className="page">
        <div className="pageHeader">
          <h1 className="pageTitle">{t('overview.title')}</h1>
          <span className="pageSub">{t('overview.loading')}</span>
        </div>
        <LoadingSkeleton count={3} />
      </div>
    )
  }

  if (!servicesData) {
    return (
      <div className="page">
        <LoadingSkeleton count={3} />
      </div>
    )
  }

  // ---- Main view ----
  return (
    <div className="page">
      <div className="pageHeader">
        <h1 className="pageTitle">{t('overview.title')}</h1>
        <span className="pageSub">
          {t('card.enabledOf', { a: visibleEnabledCount, b: ordered.length })}
        </span>
      </div>

      {modelProviders.length > 0 && (
        <div className={styles.modelBar} role="group" aria-label={t('overview.models')}>
          <span className={styles.modelLabel}>{t('overview.models')}</span>
          <button
            type="button"
            data-testid="model-chip"
            className={`${styles.modelChip} ${allShown ? styles.on : ''}`}
            aria-pressed={allShown}
            onClick={showAllModels}
            title={t('overview.modelsShowAll')}
          >
            {t('overview.modelsShowAll')}
          </button>
          {modelProviders.map((p) => {
            const hidden = hiddenModels.includes(p)
            return (
              <button
                key={p}
                type="button"
                data-testid="model-chip"
                className={`${styles.modelChip} ${hidden ? styles.off : styles.on}`}
                aria-pressed={!hidden}
                onClick={() => setHidden(p, !hidden)}
              >
                {metas?.[p]?.name ?? p}
              </button>
            )
          })}
        </div>
      )}

      {connectedEnabledCount === 0 ? (
        <EmptyState
          title={t('overview.emptyAccounts.title')}
          hint={t('overview.emptyAccounts.hint')}
          action={
            <button className="btn btn-primary" onClick={() => navigate('/settings')}>
              {t('overview.emptyAccounts.action')}
            </button>
          }
        />
      ) : !hasData ? (
        <EmptyState
          title={t('overview.noData.title')}
          hint={t('overview.noData.hint')}
          action={
            <button className="btn" onClick={retry}>
              {t('common.retry')}
            </button>
          }
        />
      ) : ordered.length === 0 ? (
        <EmptyState
          title={t('overview.noModelsSelected.title')}
          hint={t('overview.noModelsSelected.hint')}
        />
      ) : (
        <>
          <div className="metricsGrid">
            <MetricCard label={t('overview.summary.services')} value={stats?.summary.services_registered ?? services.length} />
            <MetricCard label={t('overview.summary.enabled')} value={stats?.summary.services_enabled ?? connectedEnabledCount} />
            <MetricCard
              label={t('overview.summary.alerts')}
              value={stats?.summary.active_alerts ?? alerts?.active.length ?? 0}
              tone={(stats?.summary.active_alerts ?? 0) > 0 ? 'warning' : 'neutral'}
            />
            <MetricCard
              label={t('overview.summary.errors')}
              value={stats?.summary.provider_failures ?? services.filter((s) => s.status === 'error').length}
              tone={(stats?.summary.provider_failures ?? 0) > 0 ? 'critical' : 'neutral'}
            />
            <MetricCard
              label={t('overview.summary.worst')}
              value={worst ? `${fmtNum(worst.remaining_percent)}%` : t('overview.value.none')}
              sub={worstName ?? undefined}
              tone={worst && worst.remaining_percent <= 25 ? 'warning' : worst && worst.remaining_percent <= 5 ? 'critical' : 'neutral'}
            />
            <MetricCard
              label={t('overview.summary.lowest')}
              value={lowest ? fmtAmount(lowest.remaining, lowest.currency) : t('overview.value.none')}
              sub={lowestName ?? undefined}
              tone={lowest ? 'accent' : 'neutral'}
            />
          </div>

          <div className="cardsGrid">
            {ordered.map((svc) => (
              <ServiceCard
                key={`${svc.provider}:${svc.account_id}`}
                service={svc}
                metas={metas}
                thresholds={thresholds}
                alertKeys={alertKeys}
                displayMode={displayMode}
                onOpen={(s) => navigate(`/services/${encodeURIComponent(s.provider)}/${encodeURIComponent(s.account_id)}`)}
              />
            ))}
          </div>
        </>
      )}
    </div>
  )
}
