import type { ServiceInfo, TrendPoint } from '../models/types'

/**
 * Local trend sampling: after every successful /api/services fetch we store
 * a lightweight snapshot (time / provider / account / resource / remaining /
 * percentage / status). Kept in localStorage, pruned to 30 days / 4000 points.
 * Explicitly NOT backend history — labeled as local sampling in the UI.
 */

const KEY = 'aum.trend.v1'
const MAX_AGE_MS = 30 * 24 * 60 * 60 * 1000
const MAX_POINTS = 4000

interface TrendStore {
  points: TrendPoint[]
}

function load(): TrendStore {
  try {
    const raw = localStorage.getItem(KEY)
    if (!raw) return { points: [] }
    const parsed = JSON.parse(raw) as TrendStore
    if (!Array.isArray(parsed.points)) return { points: [] }
    return parsed
  } catch {
    return { points: [] }
  }
}

function save(store: TrendStore): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(store))
  } catch {
    // storage full / unavailable — sampling is best-effort
  }
}

export function appendSnapshots(services: ServiceInfo[]): void {
  const now = Date.now()
  const store = load()
  const points = store.points
  // Deduplicate identical resource points recorded within 20s (e.g. rapid refreshes).
  const lastByKey = new Map<string, number>()
  for (let i = points.length - 1; i >= 0; i--) {
    const p = points[i]
    const k = `${p.provider}|${p.account_id}|${p.resource}`
    if (!lastByKey.has(k)) lastByKey.set(k, i)
    if (lastByKey.size > 400) break
  }

  let changed = false
  for (const svc of services) {
    if (svc.status === 'disabled' || !svc.enabled) continue
    for (const r of svc.records) {
      const k = `${svc.provider}|${svc.account_id}|${r.resource}`
      const idx = lastByKey.get(k)
      const last = idx !== undefined ? points[idx] : undefined
      if (last && now - last.t < 20_000) continue
      points.push({
        t: now,
        provider: svc.provider,
        account_id: svc.account_id,
        resource: r.resource,
        remaining: r.remaining ?? null,
        percentage: r.percentage ?? null,
        status: r.status,
      })
      lastByKey.set(k, points.length - 1)
      changed = true
    }
  }

  if (!changed) return
  prune(points)
  save({ points })
}

function prune(points: TrendPoint[]): void {
  const cutoff = Date.now() - MAX_AGE_MS
  let i = 0
  while (i < points.length && points[i].t < cutoff) i++
  if (i > 0) points.splice(0, i)
  if (points.length > MAX_POINTS) points.splice(0, points.length - MAX_POINTS)
}

export function queryTrends(opts: {
  rangeDays: number
  providers?: string[]
  resources?: string[]
  kind?: 'percent' | 'money'
}): TrendPoint[] {
  const cutoff = Date.now() - opts.rangeDays * 24 * 60 * 60 * 1000
  const store = load()
  const out: TrendPoint[] = []
  for (const p of store.points) {
    if (p.t < cutoff) continue
    if (opts.providers && opts.providers.length > 0 && !opts.providers.includes(p.provider)) continue
    if (opts.resources && opts.resources.length > 0 && !opts.resources.includes(p.resource)) continue
    if (opts.kind === 'percent' && p.percentage === null) continue
    if (opts.kind === 'money' && p.percentage !== null && p.remaining === null) continue
    out.push(p)
  }
  out.sort((a, b) => a.t - b.t)
  return out
}

export function trendSampleCount(): number {
  return load().points.length
}

export function clearTrends(): void {
  try {
    localStorage.removeItem(KEY)
  } catch {
    /* noop */
  }
}