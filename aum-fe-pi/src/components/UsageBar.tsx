import type { ReactNode } from 'react'
import styles from './UsageBar.module.css'
import type { BadgeTone } from './StatusBadge'
import { fmtNum } from '../utils/format'

interface Props {
  /** remaining percent 0–100 */
  percent?: number
  tone?: BadgeTone
  /** bar = progress bar emphasis; percent = numeric emphasis */
  mode?: 'bar' | 'percent'
  label?: ReactNode
  /** optional right-hand value suffix */
  value?: string
}

export function UsageBar({ percent = 0, tone = 'ok', mode = 'bar', label, value }: Props) {
  const clamped = Math.max(0, Math.min(100, percent))
  if (mode === 'percent') {
    return (
      <div className={styles.row}>
        {label && <span className={styles.label}>{label}</span>}
        <span className={`${styles.bigValue} ${styles[`tone-${tone}`]}`}>
          {value ?? `${fmtNum(percent)}%`}
        </span>
      </div>
    )
  }
  return (
    <div className={styles.block}>
      {(label || value) && (
        <div className={styles.row}>
          {label && <span className={styles.label}>{label}</span>}
          {value && <span className={styles.value}>{value}</span>}
        </div>
      )}
      <div className={styles.track}>
        <div
          className={`${styles.fill} ${styles[`tone-${tone}`]}`}
          style={{ width: `${clamped}%` }}
        />
      </div>
    </div>
  )
}