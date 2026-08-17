import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import { useT } from '../i18n'
import { useAlertsStore } from '../stores/alertsStore'
import { useSettingsStore } from '../stores/settingsStore'
import { useServicesStore } from '../stores/servicesStore'
import { displayNameOf } from '../utils/status'
import { fmtNum, fmtDateTime } from '../utils/format'
import { AlertTag, type AlertSeverity } from '../components/AlertTag'
import { EmptyState } from '../components/EmptyState'
import { StatusBadge } from '../components/StatusBadge'
import styles from './AlertsPage.module.css'

export function AlertsPage() {
  const t = useT()
  const alerts = useAlertsStore((s) => s.data)
  const settings = useSettingsStore((s) => s.settings)
  const metas = useSettingsStore((s) => s.metas)
  const servicesData = useServicesStore((s) => s.data)

  const active = alerts?.active ?? []
  const history = alerts?.history ?? []
  const thresholds = settings?.thresholds ?? {}

  const enriched = useMemo(
    () =>
      active.map((a) => {
        const svc = servicesData?.services.find(
          (s) => s.provider === a.provider && s.account_id === a.account_id,
        )
        return {
          item: a,
          svc,
          name: displayNameOf(a.provider, a.account_id, svc?.account, metas),
          threshold: thresholds[`${a.provider}.${a.resource}`],
        }
      }),
    [active, servicesData, metas, thresholds],
  )

  const actionFor = (kind: string, remaining: number | undefined): string => {
    if (kind === 'state') return t('alerts.action.check')
    if (remaining !== undefined && remaining <= 0) return t('alerts.action.fill')
    return t('alerts.action.wait')
  }

  return (
    <div className="page">
      <div className="pageHeader">
        <h1 className="pageTitle">{t('nav.alerts')}</h1>
        <Link className="btn" to="/settings">
          {t('alerts.adjust')}
        </Link>
      </div>

      {alerts && !alerts.enabled && (
        <div className="noticeBar noticeBar-warn">{t('alerts.overallOff')}</div>
      )}

      <section>
        <h2 className="sectionTitle" style={{ marginBottom: 12 }}>
          {t('alerts.active')}
          {enriched.length > 0 && <span className={styles.count}>{enriched.length}</span>}
        </h2>
        {enriched.length === 0 ? (
          <EmptyState compact title={t('alerts.activeEmpty')} hint={t('alerts.activeEmptyHint')} />
        ) : (
          <div className={styles.activeGrid}>
            {enriched.map(({ item, svc, name, threshold }) => {
              const severity: AlertSeverity =
                item.kind === 'numeric' && item.value <= 0 ? 'critical' : 'warning'
              const icon = severity === 'critical' ? 'stop' : 'warn'
              return (
                <div key={`${item.provider}:${item.account_id}:${item.resource}`} className={`${styles.activeCard} ${styles[`sev-${severity}`]}`}>
                  <div className={styles.activeHead}>
                    <AlertTag
                      severity={severity}
                      icon={icon}
                      label={item.kind === 'numeric' ? t('alerts.numericType') : t('alerts.statusType')}
                    />
                    <StatusBadge status={svc?.status ?? 'unavailable'} />
                  </div>
                  <div className={styles.activeTitle}>{name}</div>
                  <div className={styles.activeMeta}>
                    <span className={styles.metaItem}>
                      <span className={styles.metaLabel}>{t('alerts.resource')}</span>
                      {item.resource}
                    </span>
                    <span className={styles.metaItem}>
                      <span className={styles.metaLabel}>{t('alerts.account')}</span>
                      {item.account_id}
                    </span>
                  </div>
                  {item.kind === 'numeric' && (
                    <div className={styles.activeValues}>
                      <span className={styles.currentValue}>{fmtNum(item.value)}</span>
                      {threshold !== undefined && (
                        <span className={styles.thresholdText}>
                          {t('alerts.threshold')}：{fmtNum(threshold)}
                        </span>
                      )}
                    </div>
                  )}
                  <div className={styles.action}>
                    <span className={styles.actionLabel}>{t('alerts.action')}</span>
                    {actionFor(item.kind, item.kind === 'numeric' ? item.value : undefined)}
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </section>

      <section>
        <h2 className="sectionTitle" style={{ marginBottom: 12 }}>
          {t('alerts.history')}
          {history.length > 0 && <span className={styles.count}>{history.length}</span>}
        </h2>
        {history.length === 0 ? (
          <EmptyState compact title={t('alerts.historyEmpty')} />
        ) : (
          <div className={styles.historyList}>
            {history.map((h, i) => (
              <div key={i} className={styles.historyItem}>
                <div className={styles.historyHead}>
                  <span className={styles.historyTitle}>{h.title ?? t('alerts.unknown')}</span>
                  {h.triggered_at && (
                    <span className={styles.historyTime}>{fmtDateTime(h.triggered_at as string)}</span>
                  )}
                </div>
                {h.message && <div className={styles.historyMsg}>{h.message}</div>}
                {(h.provider || h.resource) && (
                  <div className={styles.historyMeta}>
                    {h.provider && <span className="mono">{h.provider}</span>}
                    {h.account_id && <span className="mono">{h.account_id}</span>}
                    {h.resource && <span className="mono">{h.resource}</span>}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}