import type { ReactNode } from 'react'
import styles from './MetricCard.module.css'

interface Props {
  label: string
  value: ReactNode
  sub?: ReactNode
  tone?: 'ok' | 'warning' | 'critical' | 'neutral' | 'accent'
}

export function MetricCard({ label, value, sub, tone = 'neutral' }: Props) {
  return (
    <div className={styles.card}>
      <div className={styles.label}>{label}</div>
      <div className={`${styles.value} ${styles[`tone-${tone}`]}`}>{value}</div>
      {sub && <div className={styles.sub}>{sub}</div>}
    </div>
  )
}