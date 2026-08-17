import styles from './AlertTag.module.css'

export type AlertSeverity = 'info' | 'warning' | 'critical'

interface Props {
  label: string
  severity?: AlertSeverity
  icon?: 'bell' | 'warn' | 'stop'
}

export function AlertTag({ label, severity = 'warning', icon = 'bell' }: Props) {
  return (
    <span className={`${styles.tag} ${styles[`sev-${severity}`]}`}>
      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
        {icon === 'bell' && (
          <>
            <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" strokeLinecap="round" strokeLinejoin="round" />
            <path d="M13.7 21a2 2 0 0 1-3.4 0" strokeLinecap="round" />
          </>
        )}
        {icon === 'warn' && (
          <>
            <path d="M10.3 3.8 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.8a2 2 0 0 0-3.4 0Z" strokeLinejoin="round" />
            <path d="M12 9v4" strokeLinecap="round" />
            <circle cx="12" cy="17" r="0.5" fill="currentColor" />
          </>
        )}
        {icon === 'stop' && (
          <>
            <circle cx="12" cy="12" r="9" />
            <path d="M8 12h8" strokeLinecap="round" />
          </>
        )}
      </svg>
      {label}
    </span>
  )
}