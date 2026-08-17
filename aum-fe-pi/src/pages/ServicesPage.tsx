import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useT } from '../i18n'
import { useServicesStore } from '../stores/servicesStore'
import { useAlertsStore } from '../stores/alertsStore'
import { useSettingsStore } from '../stores/settingsStore'
import { serviceDisplay } from '../utils/status'
import { ServiceCard } from '../components/ServiceCard'
import { EmptyState } from '../components/EmptyState'
import { LoadingSkeleton } from '../components/LoadingSkeleton'
import type { ServiceInfo } from '../models/types'

type Filter = 'all' | 'attention' | 'normal' | 'disabled'

const FILTERS: Filter[] = ['all', 'attention', 'normal', 'disabled']

export function ServicesPage() {
  const t = useT()
  const navigate = useNavigate()
  const [filter, setFilter] = useState<Filter>('all')
  const servicesData = useServicesStore((s) => s.data)
  const loading = useServicesStore((s) => s.loading)
  const alerts = useAlertsStore((s) => s.data)
  const settings = useSettingsStore((s) => s.settings)
  const metas = useSettingsStore((s) => s.metas)

  const thresholds = settings?.thresholds ?? {}
  const alertKeys = useMemo(
    () => new Set(alerts?.active.map((a) => `${a.provider}.${a.resource}`) ?? []),
    [alerts],
  )

  const ordered = useMemo(() => {
    const order = new Map<string, number>()
    settings?.accounts.forEach((a, i) => order.set(a.provider, i))
    const tier = (s: ServiceInfo) => serviceDisplay(s, alertKeys).severity
    return [...(servicesData?.services ?? [])].sort((a, b) => {
      const d = tier(a) - tier(b)
      if (d !== 0) return d
      return (order.get(a.provider) ?? 999) - (order.get(b.provider) ?? 999)
    })
  }, [servicesData, thresholds, alertKeys, settings])

  const filtered = useMemo(() => {
    if (filter === 'all') return ordered
    if (filter === 'disabled') return ordered.filter((s) => !s.enabled || s.status === 'disabled')
    if (filter === 'normal') return ordered.filter((s) => s.enabled && s.status === 'ok')
    return ordered.filter((s) => s.enabled && serviceDisplay(s, alertKeys).severity <= 2)
  }, [ordered, filter, thresholds, alertKeys])

  const counts = useMemo(() => {
    const attention = ordered.filter(
      (s) => s.enabled && serviceDisplay(s, alertKeys).severity <= 2,
    ).length
    const normal = ordered.filter((s) => s.enabled && s.status === 'ok').length
    const disabled = ordered.filter((s) => !s.enabled || s.status === 'disabled').length
    return { all: ordered.length, attention, normal, disabled }
  }, [ordered, thresholds, alertKeys])

  return (
    <div className="page">
      <div className="pageHeader">
        <h1 className="pageTitle">{t('nav.services')}</h1>
        <div className="tabs" role="tablist">
          {FILTERS.map((f) => (
            <button
              key={f}
              role="tab"
              aria-selected={filter === f}
              className={`tab ${filter === f ? 'active' : ''}`}
              onClick={() => setFilter(f)}
            >
              {t(
                f === 'all' ? 'common.all'
                  : f === 'attention' ? 'topbar.overallCritical'
                  : f === 'normal' ? 'status.ok'
                  : 'status.disabled',
              )}
              <span style={{ opacity: 0.65, marginLeft: 4 }}>{counts[f]}</span>
            </button>
          ))}
        </div>
      </div>

      {loading && !servicesData ? (
        <LoadingSkeleton count={3} />
      ) : filtered.length === 0 ? (
        <EmptyState title={t('overview.emptyAccounts.title')} hint={t('overview.emptyAccounts.hint')} />
      ) : (
        <div className="cardsGrid">
          {filtered.map((svc) => (
            <ServiceCard
              key={`${svc.provider}:${svc.account_id}`}
              service={svc}
              metas={metas}
              thresholds={thresholds}
              alertKeys={alertKeys}
              displayMode={settings?.display_mode ?? 'bar'}
              onOpen={(s) => navigate(`/services/${encodeURIComponent(s.provider)}/${encodeURIComponent(s.account_id)}`)}
            />
          ))}
        </div>
      )}
    </div>
  )
}