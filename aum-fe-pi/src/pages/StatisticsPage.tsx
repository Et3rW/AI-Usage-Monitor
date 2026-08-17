import { useMemo, useState } from 'react'
import { useT } from '../i18n'
import { useStatisticsStore } from '../stores/statisticsStore'
import { useServicesStore } from '../stores/servicesStore'
import { useSettingsStore } from '../stores/settingsStore'
import { queryTrends } from '../utils/trend'
import { displayNameOf } from '../utils/status'
import { fmtNum, fmtAmount } from '../utils/format'
import { MetricCard } from '../components/MetricCard'
import { TrendChart, type TrendSeries } from '../components/TrendChart'

type Range = '24h' | '7d' | '30d'
const RANGES: { key: Range; days: number }[] = [
  { key: '24h', days: 1 },
  { key: '7d', days: 7 },
  { key: '30d', days: 30 },
]

const PALETTE = ['#2f6fdb', '#2e8b6d', '#a2650f', '#7c5cd6', '#c2576b', '#3f8fa8', '#8a7a3d', '#5b6470', '#2f6fdb', '#2e8b6d']

export function StatisticsPage() {
  const t = useT()
  const [range, setRange] = useState<Range>('7d')
  const [serviceKey, setServiceKey] = useState<string>('all')
  const [resourceKey, setResourceKey] = useState<string>('all')

  const stats = useStatisticsStore((s) => s.data)
  const servicesData = useServicesStore((s) => s.data)
  const settings = useSettingsStore((s) => s.settings)
  const metas = useSettingsStore((s) => s.metas)

  const services = servicesData?.services ?? []
  const activeServices = useMemo(
    () => services.filter((s) => s.enabled && s.records.length > 0),
    [services],
  )
  const serviceOptions = useMemo(
    () => activeServices.map((s) => ({ key: `${s.provider}:${s.account_id}`, label: displayNameOf(s.provider, s.account_id, s.account, metas) })),
    [activeServices, metas],
  )

  const resourceOptions = useMemo(() => {
    const keys = new Set<string>()
    for (const s of activeServices) {
      if (serviceKey !== 'all' && `${s.provider}:${s.account_id}` !== serviceKey) continue
      for (const r of s.records) keys.add(r.resource)
    }
    return [...keys]
  }, [activeServices, serviceKey])

  const days = RANGES.find((r) => r.key === range)?.days ?? 7
  const selProvider = serviceKey === 'all' ? undefined : serviceKey.split(':')[0]

  const providers = selProvider ? [selProvider] : []
  const resources = resourceKey === 'all' ? [] : [resourceKey]

  // ---- percent trend ----
  const percentSeries = useMemo<TrendSeries[]>(() => {
    const pts = queryTrends({ rangeDays: days, providers, resources, kind: 'percent' })
    const groups = new Map<string, { t: number; v: number }[]>()
    const names = new Map<string, string>()
    for (const p of pts) {
      const key = `${p.provider}|${p.account_id}|${p.resource}`
      if (p.percentage === null) continue
      const v = Math.max(0, 100 - p.percentage)
      if (!groups.has(key)) groups.set(key, [])
      groups.get(key)!.push({ t: p.t, v })
      if (!names.has(key)) {
        names.set(key, `${displayNameOf(p.provider, p.account_id, undefined, metas)} · ${p.resource}`)
      }
    }
    let i = 0
    return [...groups.entries()].map(([key, data]) => ({
      key,
      name: names.get(key) ?? key,
      stroke: PALETTE[i++ % PALETTE.length],
      data,
    }))
  }, [days, providers, resources, metas])

  // ---- balance trend ----
  const balanceSeries = useMemo<TrendSeries[]>(() => {
    const pts = queryTrends({ rangeDays: days, providers, resources, kind: 'money' })
    const groups = new Map<string, { t: number; v: number }[]>()
    const names = new Map<string, string>()
    for (const p of pts) {
      if (p.percentage !== null || p.remaining === null) continue
      const key = `${p.provider}|${p.account_id}|${p.resource}`
      if (!groups.has(key)) groups.set(key, [])
      groups.get(key)!.push({ t: p.t, v: p.remaining })
      if (!names.has(key)) {
        names.set(key, `${displayNameOf(p.provider, p.account_id, undefined, metas)} · ${p.resource}`)
      }
    }
    let i = 0
    return [...groups.entries()].map(([key, data]) => ({
      key,
      name: names.get(key) ?? key,
      stroke: PALETTE[(i++ + 3) % PALETTE.length],
      data,
    }))
  }, [days, providers, resources, metas])

  const threshold =
    selProvider && resourceKey !== 'all'
      ? settings?.thresholds[`${selProvider}.${resourceKey}`]
      : undefined

  const summary = stats?.summary
  const status = summary?.service_status ?? {}
  const lowest = stats?.usage?.lowest_balance
  const worst = stats?.usage?.worst_remaining_percent

  return (
    <div className="page">
      <div className="pageHeader">
        <h1 className="pageTitle">{t('nav.statistics')}</h1>
      </div>

      <div className="metricsGrid">
        <MetricCard label={t('stats.registered')} value={summary?.services_registered ?? '—'} />
        <MetricCard label={t('stats.enabled')} value={summary?.services_enabled ?? '—'} />
        <MetricCard label={t('stats.normal')} value={status.ok ?? 0} tone="ok" />
        <MetricCard
          label={t('stats.warning')}
          value={status.warning ?? 0}
          tone={(status.warning ?? 0) > 0 ? 'warning' : 'neutral'}
        />
        <MetricCard
          label={t('stats.error')}
          value={status.error ?? 0}
          tone={(status.error ?? 0) > 0 ? 'critical' : 'neutral'}
        />
        <MetricCard label={t('stats.disabled')} value={status.disabled ?? 0} />
        <MetricCard label={t('stats.records')} value={summary?.records_total ?? '—'} />
        <MetricCard label={t('stats.failures')} value={summary?.provider_failures ?? '—'} />
        <MetricCard
          label={t('stats.activeAlerts')}
          value={summary?.active_alerts ?? '—'}
          tone={(summary?.active_alerts ?? 0) > 0 ? 'warning' : 'neutral'}
        />
        <MetricCard label={t('stats.alertHistory')} value={summary?.alert_history_size ?? '—'} />
        <MetricCard
          label={t('stats.lowestBalance')}
          value={lowest ? fmtAmount(lowest.remaining, lowest.currency) : t('overview.value.none')}
          sub={lowest ? displayNameOf(lowest.provider, lowest.account_id, undefined, metas) : undefined}
        />
        <MetricCard
          label={t('stats.worstPercent')}
          value={worst ? `${fmtNum(worst.remaining_percent)}%` : t('overview.value.none')}
          sub={worst ? displayNameOf(worst.provider, worst.account_id, undefined, metas) : undefined}
        />
      </div>

      <div className="sectionRow">
        <h2 className="sectionTitle">{t('stats.trendTitle')}</h2>
        <div className="sectionRow" style={{ gap: 12 }}>
          <select
            className="text-input"
            style={{ width: 200 }}
            value={serviceKey}
            onChange={(e) => {
              setServiceKey(e.target.value)
              setResourceKey('all')
            }}
          >
            <option value="all">{t('stats.allServices')}</option>
            {serviceOptions.map((o) => (
              <option key={o.key} value={o.key}>
                {o.label}
              </option>
            ))}
          </select>
          <select
            className="text-input"
            style={{ width: 140 }}
            value={resourceKey}
            onChange={(e) => setResourceKey(e.target.value)}
          >
            <option value="all">{t('stats.resource')}</option>
            {resourceOptions.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
          <div className="rangeTabs" role="tablist">
            {RANGES.map((r) => (
              <button
                key={r.key}
                role="tab"
                aria-selected={range === r.key}
                className={`rangeTab ${range === r.key ? 'active' : ''}`}
                onClick={() => setRange(r.key)}
              >
                {t(`stats.range.${r.key}`)}
              </button>
            ))}
          </div>
        </div>
      </div>

      <TrendChart
        title={t('stats.percentChart')}
        unit="%"
        series={percentSeries}
        rangeDays={days}
        yDomain={[0, 100]}
        threshold={threshold}
        emptyTitle={t('stats.trendEmpty')}
        emptyHint={t('stats.trendEmptyHint')}
      />
      <TrendChart
        title={t('stats.balanceChart')}
        unit=""
        series={balanceSeries}
        rangeDays={days}
        threshold={undefined}
        emptyTitle={t('stats.trendEmpty')}
        emptyHint={t('stats.trendEmptyHint')}
      />
    </div>
  )
}
export default StatisticsPage
