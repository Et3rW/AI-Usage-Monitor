import { computeCountdown } from '../utils/format'
import { useNow } from '../hooks/useNow'
import { useT } from '../i18n'
import styles from './Countdown.module.css'

interface Props {
  resetAt?: string | null
  className?: string
}

/** Localized reset countdown, refreshed once per minute. */
export function Countdown({ resetAt, className }: Props) {
  const t = useT()
  const now = useNow(60_000)
  const info = computeCountdown(resetAt, now)

  let text: string
  let kind: 'normal' | 'soon' | 'past' | 'none' = 'normal'
  if (info.kind === 'none') {
    text = '—'
    kind = 'none'
  } else if (info.kind === 'invalid') {
    text = t('cd.invalid', { raw: info.raw ?? '' })
  } else if (info.kind === 'ago') {
    kind = 'past'
    const { agoDays, agoHours, agoMinutes } = info
    if (agoDays && agoDays > 0) text = t('cd.dayUnit', { n: agoDays })
    else if (agoHours && agoHours > 0 && agoMinutes && agoMinutes > 0)
      text = `${t('cd.hourUnit', { n: agoHours })} ${t('cd.minuteUnit', { n: agoMinutes })}`
    else if (agoHours && agoHours > 0) text = t('cd.hourUnit', { n: agoHours })
    else text = t('cd.minuteUnit', { n: Math.max(1, agoMinutes ?? 0) })
    text = t('cd.resetAgo', { text })
  } else {
    if (info.display === 'minutes') {
      if ((info.minutes ?? 0) <= 5) kind = 'soon'
      text = t('cd.resetInMin', { n: info.minutes ?? 0 })
    } else if (info.display === 'hours') {
      text = t('cd.resetInHour', { h: info.hours ?? 0, m: info.minutes ?? 0 })
    } else if (info.display === 'tomorrow') {
      text = t('cd.resetTomorrow', { time: info.timeLabel ?? '' })
    } else {
      text = t('cd.resetDate', {
        month: info.month ?? 0,
        day: info.day ?? 0,
        time: info.timeLabel ?? '',
      })
    }
  }

  return (
    <span className={`${styles.countdown} ${styles[kind]} ${className ?? ''}`} title={text}>
      {text}
    </span>
  )
}