import type { UsageRecord } from '../models/types'

/** Strip meaningless trailing decimals, keep tabular numerals. */
export function fmtNum(v: number | null | undefined, maxDecimals = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  const abs = Math.abs(v)
  let maxFrac = maxDecimals
  if (abs >= 1000) maxFrac = 0
  else if (abs >= 100) maxFrac = 0
  else if (abs >= 10) maxFrac = abs % 1 === 0 ? 0 : 1
  else if (abs >= 1) maxFrac = abs % 1 === 0 ? 0 : 1
  else maxFrac = 2
  return v.toLocaleString('en-US', { maximumFractionDigits: maxFrac })
}

export function fmtPercent(v: number | null | undefined): string {
  const n = fmtNum(v)
  return n === '—' ? '—' : `${n}%`
}

export function fmtAmount(v: number | null | undefined, currency?: string): string {
  const n = fmtNum(v)
  if (n === '—') return '—'
  return currency ? `${n} ${currency}` : n
}

function parseDate(input: string): Date | null {
  const d = new Date(input)
  return Number.isNaN(d.getTime()) ? null : d
}

export function fmtDateTime(iso: string | null | undefined, locale = 'zh-CN'): string {
  if (!iso) return '—'
  const d = parseDate(iso)
  if (!d) return iso
  return d.toLocaleString(locale, {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function fmtTime(isoOrDate: string | number | Date, locale = 'zh-CN'): string {
  const d = typeof isoOrDate === 'object' ? isoOrDate : new Date(isoOrDate)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' })
}

export function fmtClockTime(ms: number, locale = 'zh-CN'): string {
  const d = new Date(ms)
  return d.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

/** Durations as numeric parts (localized text is composed in components). */
export function fmtDurationParts(ms: number): { hours: number; minutes: number; days: number } {
  const totalMin = Math.max(0, Math.round(ms / 60_000))
  return {
    days: Math.floor(totalMin / (60 * 24)),
    hours: Math.floor((totalMin % (60 * 24)) / 60),
    minutes: totalMin % 60,
  }
}

export interface CountdownInfo {
  kind: 'none' | 'pending' | 'ago' | 'invalid'
  display?: 'minutes' | 'hours' | 'tomorrow' | 'date'
  minutes?: number
  hours?: number
  days?: number
  timeLabel?: string
  month?: number
  day?: number
  agoHours?: number
  agoMinutes?: number
  agoDays?: number
  raw?: string
}

function sameDay(a: Date, b: Date): boolean {
  return (
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate()
  )
}

/**
 * Countdown rules (all times interpreted in the local timezone):
 * - reset in the past → "已于 X 前重置"
 * - reset within ~1h → "X 分钟后重置"
 * - reset later today → "X 小时 Y 分钟后重置"
 * - reset tomorrow → "明天 HH:mm 重置"
 * - further out → "M月D日 HH:mm 重置"
 * - unparseable → raw formatted value, never a bogus countdown
 */
export function computeCountdown(resetAt: string | null | undefined, now: number): CountdownInfo {
  if (!resetAt) return { kind: 'none' }
  const d = parseDate(resetAt)
  if (!d) return { kind: 'invalid', raw: resetAt }

  const diff = d.getTime() - now
  if (diff <= 0) {
    const ago = fmtDurationParts(-diff)
    return { kind: 'ago', agoDays: ago.days, agoHours: ago.hours, agoMinutes: ago.minutes }
  }

  const timeLabel = fmtTime(d)
  const tomorrow = new Date(now)
  tomorrow.setDate(tomorrow.getDate() + 1)

  if (diff < 60 * 60 * 1000) {
    return { kind: 'pending', display: 'minutes', minutes: Math.max(1, Math.ceil(diff / 60_000)), timeLabel }
  }
  if (sameDay(d, new Date(now))) {
    const h = Math.floor(diff / 3_600_000)
    const m = Math.floor((diff % 3_600_000) / 60_000)
    return { kind: 'pending', display: 'hours', hours: h, minutes: m, timeLabel }
  }
  if (sameDay(d, tomorrow)) {
    return { kind: 'pending', display: 'tomorrow', timeLabel, month: d.getMonth() + 1, day: d.getDate() }
  }
  return { kind: 'pending', display: 'date', timeLabel, month: d.getMonth() + 1, day: d.getDate() }
}

export function resourceLabelKey(resource: string): string | null {
  const map: Record<string, string> = {
    '5h': 'res.5h',
    weekly: 'res.weekly',
    monthly: 'res.monthly',
    balance: 'res.balance',
    credits: 'res.credits',
    primary: 'res.primary',
    secondary: 'res.secondary',
  }
  return map[resource] ?? null
}

/** Remaining percentage of a usage record (0–100), or null when not computable. */
export function recordRemainingPercent(r: UsageRecord): number | null {
  if (r.remaining !== null && r.remaining !== undefined && r.limit) {
    return (r.remaining / r.limit) * 100
  }
  if (r.percentage !== null && r.percentage !== undefined && r.percentage !== null) {
    return Math.max(0, 100 - r.percentage)
  }
  return null
}