import { useT } from '../i18n'
import { serviceStatusMeta } from '../utils/status'
import styles from './StatusBadge.module.css'

export type BadgeTone = 'ok' | 'warning' | 'critical' | 'neutral' | 'muted' | 'info'

interface Props {
  tone?: BadgeTone
  label?: string
  labelKey?: string
  /** backend status string; resolves tone + label automatically */
  status?: string
  size?: 'sm' | 'md'
  withDot?: boolean
}

export function StatusBadge({ tone, label, labelKey, status, size = 'sm', withDot = true }: Props) {
  const t = useT()
  let resolvedTone: BadgeTone = tone ?? 'neutral'
  let resolvedLabel = label
  if (status && serviceStatusMeta[status]) {
    resolvedTone = serviceStatusMeta[status].tone
    if (!label) resolvedLabel = t(serviceStatusMeta[status].key)
  }
  if (labelKey && !label) resolvedLabel = t(labelKey)
  if (resolvedLabel === undefined) resolvedLabel = t('common.unknown')

  const cls = [styles.badge, styles[`tone-${resolvedTone}`], size === 'md' ? styles.md : '']
    .filter(Boolean)
    .join(' ')

  return (
    <span className={cls}>
      {withDot && <span className={styles.dot} aria-hidden />}
      <span>{resolvedLabel}</span>
    </span>
  )
}