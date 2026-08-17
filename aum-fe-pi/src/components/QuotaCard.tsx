import { useT } from '../i18n'
import type { UsageRecord } from '../models/types'
import { resourceKind, recordTone } from '../utils/status'
import { fmtNum, fmtAmount, fmtDateTime, recordRemainingPercent, resourceLabelKey } from '../utils/format'
import { StatusBadge, type BadgeTone } from './StatusBadge'
import { UsageBar } from './UsageBar'
import { Countdown } from './Countdown'
import styles from './QuotaCard.module.css'

interface Props {
  record: UsageRecord
  metas: Parameters<typeof resourceKind>[2]
  thresholds: Record<string, number>
}

export function QuotaCard({ record, metas, thresholds }: Props) {
  const t = useT()
  const provider = record.provider
  const kind = resourceKind(provider, record.resource, metas)
  const threshold = thresholds[`${provider}.${record.resource}`]
  const tone = recordTone(record, kind, threshold) as BadgeTone
  const pct = recordRemainingPercent(record)
  const labelKey = resourceLabelKey(record.resource)
  const label = labelKey ? t(labelKey) : record.resource
  const currency = record.meta?.currency
  const isError = record.status === 'error'

  return (
    <div className={`${styles.card} ${styles[`tone-${tone}`]}`}>
      <div className={styles.head}>
        <div className={styles.titleBlock}>
          <span className={styles.title}>{label}</span>
          {record.meta?.description && (
            <span className={styles.desc} title={record.meta.description}>
              {record.meta.description}
            </span>
          )}
        </div>
        <StatusBadge status={record.status} tone={isError ? 'critical' : undefined} />
      </div>

      {isError ? (
        <div className={styles.errorBox}>
          <span className={styles.errorLabel}>{t('card.errorSummary')}</span>
          <span className={styles.errorText}>{record.error ?? t('common.unknown')}</span>
        </div>
      ) : kind === 'percent' && pct !== null ? (
        <div className={styles.body}>
          <div className={styles.bigRow}>
            <span className={`${styles.big} ${styles[`tone-${tone}`]}`}>{fmtNum(pct)}%</span>
            <span className={styles.bigLabel}>{t('detail.quota.remainingPercent')}</span>
          </div>
          <UsageBar percent={pct} tone={tone} mode="bar" />
          <div className={styles.grid}>
            <div className={styles.gridItem}>
              <span className={styles.gridLabel}>{t('detail.quota.used')}</span>
              <span className={styles.gridValue}>{fmtNum(record.used)}</span>
            </div>
            <div className={styles.gridItem}>
              <span className={styles.gridLabel}>{t('detail.quota.limit')}</span>
              <span className={styles.gridValue}>{fmtNum(record.limit)}</span>
            </div>
            <div className={styles.gridItem}>
              <span className={styles.gridLabel}>{t('detail.quota.remaining')}</span>
              <span className={styles.gridValue}>{fmtNum(record.remaining)}</span>
            </div>
          </div>
        </div>
      ) : kind === 'money' || (kind === 'unknown' && pct === null) ? (
        <div className={styles.body}>
          <div className={styles.bigRow}>
            <span className={`${styles.big} ${styles[`tone-${tone}`]}`}>
              {fmtAmount(record.remaining, currency)}
            </span>
            <span className={styles.bigLabel}>{t('detail.quota.remaining')}</span>
          </div>
          {(record.used !== null && record.used !== undefined) && (
            <div className={styles.usedLine}>
              {t('card.used')} {fmtNum(record.used)}
            </div>
          )}
        </div>
      ) : (
        <div className={styles.body}>
          <div className={styles.stateRow}>
            <StatusBadge status={record.status} size="md" />
            {record.meta?.official_status && (
              <span className={styles.official}>
                {t('detail.info.officialStatus')}：{record.meta.official_status}
              </span>
            )}
          </div>
        </div>
      )}

      <div className={styles.foot}>
        {(record.reset_at || (kind === 'percent' || kind === 'money')) && (
          <div className={styles.footItem}>
            <span className={styles.footLabel}>{t('detail.quota.reset')}</span>
            <Countdown resetAt={record.reset_at} />
          </div>
        )}
        {record.updated_at && (
          <div className={styles.footItem}>
            <span className={styles.footLabel}>{t('detail.quota.updatedAt')}</span>
            <span className={styles.footValue}>{fmtDateTime(record.updated_at)}</span>
          </div>
        )}
      </div>

      {record.meta?.source && (
        <div className={styles.source}>
          {t('detail.quota.source')}：<span className="mono">{record.meta.source}</span>
        </div>
      )}
    </div>
  )
}