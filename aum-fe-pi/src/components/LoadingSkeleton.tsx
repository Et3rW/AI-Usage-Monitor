import styles from './LoadingSkeleton.module.css'

interface Props {
  count?: number
}

/** Overview skeleton shown only on first load (never alongside stale data). */
export function LoadingSkeleton({ count = 3 }: Props) {
  return (
    <div className={styles.grid}>
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className={styles.card}>
          <div className={styles.header}>
            <div className={`skeleton ${styles.name}`} />
            <div className={`skeleton ${styles.badge}`} />
          </div>
          <div className={styles.body}>
            {[0, 1, 2].map((j) => (
              <div key={j} className={styles.barRow}>
                <div className={`skeleton ${styles.barLabel}`} />
                <div className={`skeleton ${styles.bar}`} />
              </div>
            ))}
          </div>
          <div className={`skeleton ${styles.footer}`} />
        </div>
      ))}
    </div>
  )
}