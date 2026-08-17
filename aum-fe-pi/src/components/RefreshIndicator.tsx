import styles from './RefreshIndicator.module.css'

interface Props {
  active: boolean
  text: string
  size?: 'sm' | 'md'
}

export function RefreshIndicator({ active, text, size = 'sm' }: Props) {
  return (
    <span className={`${styles.wrap} ${size === 'md' ? styles.md : ''}`}>
      {active && <span className={styles.spinner} aria-hidden />}
      <span className={styles.text}>{text}</span>
    </span>
  )
}