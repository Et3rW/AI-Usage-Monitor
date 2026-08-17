import type { ReactNode } from 'react'
import styles from './ErrorState.module.css'

interface Props {
  title?: string
  message?: string
  actions?: ReactNode
  compact?: boolean
}

export function ErrorState({ title, message, actions, compact }: Props) {
  return (
    <div className={`${styles.wrap} ${compact ? styles.compact : ''}`}>
      <div className={styles.icon} aria-hidden>
        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6">
          <circle cx="12" cy="12" r="9" />
          <path d="M12 8v5" strokeLinecap="round" />
          <circle cx="12" cy="16" r="0.5" fill="currentColor" />
        </svg>
      </div>
      {title && <div className={styles.title}>{title}</div>}
      {message && <div className={styles.message}>{message}</div>}
      {actions && <div className={styles.actions}>{actions}</div>}
    </div>
  )
}