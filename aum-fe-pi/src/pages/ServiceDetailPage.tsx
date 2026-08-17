import { useMemo } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useT } from '../i18n'
import { useServicesStore } from '../stores/servicesStore'
import { useSettingsStore } from '../stores/settingsStore'
import { refreshData } from '../stores/app'
import { displayNameOf } from '../utils/status'
import { fmtDateTime, fmtClockTime } from '../utils/format'
import { StatusBadge } from '../components/StatusBadge'
import { QuotaCard } from '../components/QuotaCard'
import { ErrorState } from '../components/ErrorState'
import { EmptyState } from '../components/EmptyState'
import styles from './ServiceDetailPage.module.css'

export function ServiceDetailPage() {
  const t = useT()
  const navigate = useNavigate()
  const { provider = '', accountId = '' } = useParams()
  const servicesData = useServicesStore((s) => s.data)
  const metas = useSettingsStore((s) => s.metas)
  const thresholds = useSettingsStore((s) => s.settings?.thresholds) ?? {}

  const service = useMemo(
    () => servicesData?.services.find((s) => s.provider === provider && s.account_id === accountId) ?? null,
    [servicesData, provider, accountId],
  )

  if (!service) {
    return (
      <div className="page">
        <div className="pageHeader">
          <Link to="/" className={styles.backLink}>
            ← {t('detail.back')}
          </Link>
        </div>
        <EmptyState
          title={t('common.noData')}
          hint={provider && accountId ? `${provider} · ${accountId}` : undefined}
          action={
            <button className="btn" onClick={() => void refreshData()}>
              {t('common.retry')}
            </button>
          }
        />
      </div>
    )
  }

  const title = displayNameOf(provider, accountId, service.account, metas)
  const lastUpdate = service.records[0]?.updated_at ?? servicesData?.updated_at ?? null
  const partialError = service.status !== 'error' && service.records.some((r) => r.status === 'error')
  const isError = service.status === 'error'
  const hasRecords = service.records.length > 0
  const sources = [...new Set(service.records.map((r) => r.meta?.source).filter(Boolean))] as string[]
  const officialStatuses = [
    ...new Set(service.records.map((r) => r.meta?.official_status).filter(Boolean)),
  ] as string[]

  return (
    <div className="page">
      <div className={styles.header}>
        <button className={styles.backBtn} onClick={() => navigate(-1)}>
          ← {t('detail.back')}
        </button>
        <div className={styles.titleRow}>
          <h1 className={styles.title}>{title}</h1>
          {service.account_id && <span className={styles.accountId}>{service.account_id}</span>}
          <StatusBadge status={service.status} size="md" />
        </div>
        <div className={styles.metaLine}>
          <span>
            {t('detail.lastUpdate')}：<strong className="mono-num">{lastUpdate ? fmtClockTime(new Date(lastUpdate).getTime()) : t('common.unknown')}</strong>
          </span>
          <button className="btn" onClick={() => void refreshData()}>
            {t('detail.retry')}
          </button>
        </div>
      </div>

      {isError && (
        <ErrorState
          title={t('detail.accountError')}
          message={service.error ?? undefined}
          actions={
            <button className="btn btn-primary" onClick={() => void refreshData()}>
              {t('detail.retry')}
            </button>
          }
        />
      )}

      {partialError && <div className="noticeBar noticeBar-warn">{t('detail.partialError')}</div>}

      {!isError && !hasRecords && (
        <EmptyState title={t('detail.noRecords')} hint={t('detail.noRecordsHint')} />
      )}

      {hasRecords && (
        <div className={styles.grid}>
          {service.records.map((r) => (
            <QuotaCard
              key={r.resource}
              record={r}
              metas={metas}
              thresholds={thresholds}
            />
          ))}
        </div>
      )}

      <details className={styles.info}>
        <summary className={styles.infoSummary}>{t('detail.infoTitle')}</summary>
        <div className={styles.infoBody}>
          <div className={styles.infoRow}>
            <span className={styles.infoLabel}>{t('detail.info.provider')}</span>
            <span>{metas?.[provider]?.name ?? provider}</span>
          </div>
          <div className={styles.infoRow}>
            <span className={styles.infoLabel}>{t('detail.info.accountId')}</span>
            <span className="mono">{service.account_id}</span>
          </div>
          {sources.length > 0 && (
            <div className={styles.infoRow}>
              <span className={styles.infoLabel}>{t('detail.info.source')}</span>
              <span className="mono">{sources.join('；')}</span>
            </div>
          )}
          {officialStatuses.length > 0 && (
            <div className={styles.infoRow}>
              <span className={styles.infoLabel}>{t('detail.info.officialStatus')}</span>
              <span>{officialStatuses.join('；')}</span>
            </div>
          )}
          <div className={styles.infoRow}>
            <span className={styles.infoLabel}>{t('detail.info.updatedAt')}</span>
            <span className="mono-num">{lastUpdate ? fmtDateTime(lastUpdate) : t('common.unknown')}</span>
          </div>
        </div>
      </details>
    </div>
  )
}