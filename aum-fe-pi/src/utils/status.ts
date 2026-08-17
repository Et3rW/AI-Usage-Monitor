import type { ProviderMetas, ServiceInfo, UsageRecord } from '../models/types'
import { recordRemainingPercent } from './format'

export type DisplayTone = 'ok' | 'warning' | 'critical' | 'neutral' | 'muted' | 'info'

export interface StatusMeta {
  tone: DisplayTone
  key: string
}

export const serviceStatusMeta: Record<string, StatusMeta> = {
  ok: { tone: 'ok', key: 'status.ok' },
  warning: { tone: 'warning', key: 'status.warning' },
  error: { tone: 'critical', key: 'status.error' },
  unavailable: { tone: 'neutral', key: 'status.unavailable' },
  disabled: { tone: 'muted', key: 'status.disabled' },
}

/** Display severity: lower is more urgent (used for sorting). */
export type Severity = 0 | 1 | 2 | 3 | 4 | 5 | 6

export interface ServiceDisplay {
  severity: Severity
  meta: StatusMeta
  reason?: string
  exhausted: boolean
  low: boolean
}

/**
 * Sort priority per task spec:
 * exhausted/critical → warning → error → ok-but-low → ok → unavailable → disabled.
 * Stable within a tier, so settings account order is preserved.
 */
export function serviceDisplay(
  svc: ServiceInfo,
  alertKeys: Set<string>,
): ServiceDisplay {
  const disabled = svc.status === 'disabled' || !svc.enabled
  if (disabled) {
    return { severity: 6, meta: serviceStatusMeta.disabled, exhausted: false, low: false }
  }
  if (svc.status === 'unavailable') {
    return { severity: 5, meta: serviceStatusMeta.unavailable, exhausted: false, low: false }
  }
  if (svc.status === 'error') {
    return {
      severity: 2,
      meta: serviceStatusMeta.error,
      reason: svc.error ?? undefined,
      exhausted: false,
      low: false,
    }
  }

  const worst = worstRemainingPercent(svc)
  const hasAlert = svc.records.some((r) => alertKeys.has(`${svc.provider}.${r.resource}`))
  const exhausted = worst !== null && worst <= 0.5
  const low = worst !== null && worst < 25

  if (svc.status === 'warning') {
    if (exhausted) {
      return { severity: 0, meta: serviceStatusMeta.error, reason: 'card.exhausted', exhausted: true, low: true }
    }
    return { severity: 1, meta: serviceStatusMeta.warning, exhausted: false, low }
  }
  // ok
  if (exhausted) {
    return { severity: 0, meta: serviceStatusMeta.error, reason: 'card.exhausted', exhausted: true, low: true }
  }
  if (hasAlert) {
    return { severity: 1, meta: serviceStatusMeta.warning, exhausted: false, low }
  }
  if (low) {
    return { severity: 3, meta: serviceStatusMeta.warning, exhausted: false, low: true, reason: 'card.lowText' }
  }
  return { severity: 4, meta: serviceStatusMeta.ok, exhausted: false, low: false }
}

export function worstRemainingPercent(svc: ServiceInfo): number | null {
  let worst: number | null = null
  for (const r of svc.records) {
    const pct = recordRemainingPercent(r)
    if (pct === null) continue
    if (worst === null || pct < worst) worst = pct
  }
  return worst
}

export function resourceKind(
  provider: string,
  resource: string,
  metas: ProviderMetas | null,
): 'percent' | 'money' | 'state' | 'unknown' {
  const meta = metas?.[provider]
  if (meta) {
    const found = meta.resources.find(([res]) => res === resource)
    if (found) return found[1]
  }
  return 'unknown'
}

export function recordTone(
  r: UsageRecord,
  kind: 'percent' | 'money' | 'state' | 'unknown',
  threshold: number | undefined,
): DisplayTone {
  if (r.status === 'error') return 'critical'
  if (kind === 'state') {
    return r.status === 'ok' ? 'ok' : r.status === 'warning' ? 'warning' : 'neutral'
  }
  const rem = r.remaining
  if (rem !== null && rem !== undefined) {
    if (rem <= 0) return 'critical'
    if (kind === 'money') {
      if (threshold !== undefined && threshold > 0 && rem <= threshold) return 'warning'
      return 'ok'
    }
  }
  const pct = recordRemainingPercent(r)
  if (pct === null) return 'neutral'
  if (pct <= 0.5) return 'critical'
  if (threshold !== undefined && pct <= threshold) return 'warning'
  return 'ok'
}

export function alertKeyOf(provider: string, resource: string): string {
  return `${provider}.${resource}`
}

export function displayNameOf(
  provider: string,
  accountId: string,
  account: string | undefined,
  metas: ProviderMetas | null,
): string {
  const meta = metas?.[provider]
  const base = meta?.name ?? provider
  if (account && account !== provider && account !== accountId) return `${base} · ${account}`
  if (accountId && accountId !== 'main' && accountId !== provider) return `${base} · ${accountId}`
  return base
}