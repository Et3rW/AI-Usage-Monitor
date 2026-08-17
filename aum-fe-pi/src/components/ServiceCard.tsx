import { useMemo } from 'react'
import { useT } from '../i18n'
import type { DisplayMode, ProviderMetas, ServiceInfo, UsageRecord } from '../models/types'
import { serviceDisplay, resourceKind, alertKeyOf } from '../utils/status'
import { recordRemainingPercent, fmtNum, fmtAmount, resourceLabelKey, fmtClockTime } from '../utils/format'
import { StatusBadge, type BadgeTone } from './StatusBadge'
import { UsageBar } from './UsageBar'
import { Countdown } from './Countdown'
import { AlertTag } from './AlertTag'
import styles from './ServiceCard.module.css'

interface Props {
  service: ServiceInfo
  metas: ProviderMetas | null
  thresholds: Record<string, number>
  alertKeys: Set<string>
  displayMode: DisplayMode
  onOpen: (svc: ServiceInfo) => void
  showFooter?: boolean
}

/** The 1–3 most important quota windows (most at risk first). */
function importantRecords(svc: ServiceInfo, metas: ProviderMetas | null): UsageRecord[] {
  const groups: Record<'percent' | 'money' | 'state', UsageRecord[]> = {
    percent: [],
    money: [],
    state: [],
  }
  for (const r of svc.records) {
    const kind = resourceKind(svc.provider, r.resource, metas)
    groups[kind === 'percent' ? 'percent' : kind === 'money' ? 'money' : 'state'].push(r)
  }
  const val = (r: UsageRecord) =>
    resourceKind(svc.provider, r.resource, metas) === 'percent'
      ? recordRemainingPercent(r) ?? Number.MAX_SAFE_INTEGER
      : (r.remaining ?? Number.MAX_SAFE_INTEGER)
  for (const key of ['percent', 'money', 'state'] as const) {
    groups[key].sort((a, b) => val(a) - val(b))
  }
  return [...groups.percent, ...groups.money, ...groups.state].slice(0, 3)
}

export function ServiceCard({ service, metas, thresholds, alertKeys, displayMode, onOpen, showFooter = true }: Props) {
  const t = useT()
  const display = serviceDisplay(service, alertKeys)
  const records = useMemo(() => importantRecords(service, metas), [service, metas])
  const metaName = metas?.[service.provider]?.name
  const title = metaName && metaName !== service.account ? metaName : service.account

  const tone = display.meta.tone as BadgeTone
  const disabled = service.status === 'disabled' || !service.enabled
  const isError = service.status === 'error'

  return (
    <button
      type="button"
      className={`${styles.card} ${disabled ? styles.disabled : ''} ${styles[`tone-${tone}`]}`}
      onClick={() => onOpen(service)}
      title={t('card.clickHint')}
    >
      <div className={styles.head}>
        <div className={styles.titleBlock}>
          <span className={styles.title}>{title}</span>
          {service.account_id && service.account_id !== service.provider && (
            <span className={styles.accountId}>{service.account_id}</span>
          )}
        </div>
        <StatusBadge status={service.status} labelKey={display.meta.key} />
      </div>

      {display.exhausted && <AlertTag severity="critical" icon="stop" label={t('card.exhausted')} />}

      {!disabled && records.length === 0 && service.status !== 'error' && (
        <div className={styles.noRecords}>{t('card.noRecords')}</div>
      )}

      {!disabled && records.length > 0 && (
        <div className={styles.records}>
          {records.map((r) => {
            const kind = resourceKind(service.provider, r.resource, metas)
            const pct = recordRemainingPercent(r)
            const threshold = thresholds[alertKeyOf(service.provider, r.resource)]
            const labelKey = resourceLabelKey(r.resource)
            const label = labelKey ? t(labelKey) : r.resource
            const hasAlert = alertKeys.has(alertKeyOf(service.provider, r.resource))
            if (kind === 'percent' && pct !== null) {
              const tone = pct <= 0.5 ? 'critical' : pct <= (threshold ?? 0) ? 'warning' : 'ok'
              const value = `${fmtNum(pct)}%`
              const labelNode = (
                <>
                  {label}
                  {hasAlert && <AlertTag severity="warning" label={t('alerts.tag')} icon="bell" />}
                </>
              )
              return (
                <div key={r.resource} className={styles.rec}>
                  {displayMode === 'percent' ? (
                    <UsageBar mode="percent" label={labelNode} value={value} tone={tone} />
                  ) : (
                    <>
                      <div className={styles.recTop}>
                        <span className={styles.resName}>{labelNode}</span>
                        <span className={`${styles.recValue} ${styles[`val-${tone}`]}`}>{value}</span>
                      </div>
                      <UsageBar percent={pct} tone={tone} mode="bar" />
                    </>
                  )}
                  <div className={styles.recFoot}>
                    <Countdown resetAt={r.reset_at} />
                    <span className={styles.recUsed}>
                      {t('card.used')} {fmtNum(r.used)}
                    </span>
                  </div>
                </div>
              )
            }
            if (kind === 'money' || (kind === 'unknown' && pct === null)) {
              const currency = r.meta?.currency
              return (
                <div key={r.resource} className={styles.rec}>
                  <div className={styles.recTop}>
                    <span className={styles.resName}>
                      {label}
                      {hasAlert && <AlertTag severity="warning" label="" icon="bell" />}
                    </span>
                    <span className={`${styles.recValue} ${styles[`val-${(r.remaining ?? 0) <= 0 ? 'critical' : (threshold ?? 0) > 0 && (r.remaining ?? 0) <= threshold ? 'warning' : 'ok'}`]}`}>
                      {fmtAmount(r.remaining, currency)}
                    </span>
                  </div>
                  <div className={styles.recFoot}>
                    <Countdown resetAt={r.reset_at} />
                    {r.used !== null && r.used !== undefined && (
                      <span className={styles.recUsed}>{t('card.used')} {fmtNum(r.used)}</span>
                    )}
                  </div>
                </div>
              )
            }
            return (
              <div key={r.resource} className={styles.rec}>
                <div className={styles.recTop}>
                  <span className={styles.resName}>{label}</span>
                  <StatusBadge status={r.status} />
                </div>
              </div>
            )
          })}
        </div>
      )}

      {isError && service.error && (
        <div className={styles.errorBox}>
          <span className={styles.errorLabel}>{t('card.errorSummary')}</span>
          <span className={styles.errorText}>{service.error}</span>
        </div>
      )}

      {disabled && (
        <div className={styles.disabledHint}>{service.status === 'disabled' ? t('status.disabled') : t('status.disabled')}</div>
      )}

      {showFooter && service.records[0]?.updated_at && (
        <div className={styles.foot}>
          {t('card.lastUpdate', { time: fmtClockTime(new Date(service.records[0].updated_at).getTime()) })}
        </div>
      )}
    </button>
  )
}