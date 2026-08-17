import { request } from './client'
import type {
  AlertsData,
  HealthData,
  ProvidersData,
  RefreshResult,
  ServicesData,
  SettingsData,
  StatisticsData,
} from '../models/types'

/** GET /health */
export function getHealth(): Promise<HealthData> {
  return request<HealthData>('/health', { timeoutMs: 8_000 })
}

/** GET /api/services */
export function getServices(): Promise<ServicesData> {
  return request<ServicesData>('/api/services', { timeoutMs: 60_000 })
}

/** GET /api/statistics */
export function getStatistics(): Promise<StatisticsData> {
  return request<StatisticsData>('/api/statistics', { timeoutMs: 30_000 })
}

/** GET /api/settings */
export function getSettings(): Promise<SettingsData> {
  return request<SettingsData>('/api/settings', { timeoutMs: 10_000 })
}

/** PUT /api/settings — partial update; only provided fields are written. */
export function putSettings(payload: Record<string, unknown>): Promise<SettingsData> {
  return request<SettingsData>('/api/settings', { method: 'PUT', body: payload, timeoutMs: 10_000 })
}

/** GET /api/alerts */
export function getAlerts(): Promise<AlertsData> {
  return request<AlertsData>('/api/alerts', { timeoutMs: 10_000 })
}

/** GET /api/providers — registered provider metadata (no credentials). */
export function getProviders(): Promise<ProvidersData> {
  return request<ProvidersData>('/api/providers', { timeoutMs: 10_000 })
}

/**
 * POST /api/refresh — synchronous manual refresh.
 * Returns 409 CONFLICT when a refresh is already running.
 * Provider-level rate limiting may throttle very frequent calls.
 */
export function postRefresh(): Promise<RefreshResult> {
  return request<RefreshResult>('/api/refresh', { method: 'POST', timeoutMs: 120_000 })
}