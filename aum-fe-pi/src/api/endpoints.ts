import { request } from './client'
import type {
  AccountsCredentialsData,
  AddedAccount,
  AlertsData,
  CredentialMutationResult,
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

// ---- accounts & credentials (desktop "账户与凭据" capability in the web UI) ----

/** GET /api/accounts/credentials — per-account credential presence (booleans only). */
export function getCredentialStatus(): Promise<AccountsCredentialsData> {
  return request<AccountsCredentialsData>('/api/accounts/credentials', { timeoutMs: 10_000 })
}

/**
 * POST /api/accounts — add an account, optionally storing its API key into
 * the local credential store in one step.  `id`/`name` are optional: omit
 * them (or pass undefined) and the backend falls back to "main" / the
 * provider display name.  Pass `credential: undefined` (or omit it) to add
 * the account without a key.
 */
export function addAccount(body: {
  provider: string
  id?: string
  name?: string
  enabled?: boolean
  credential?: string
}): Promise<AddedAccount> {
  return request<AddedAccount>('/api/accounts', {
    method: 'POST',
    body: {
      provider: body.provider,
      id: body.id || undefined,
      name: body.name || undefined,
      enabled: body.enabled ?? true,
      credential: body.credential?.trim() ? body.credential.trim() : undefined,
    },
    timeoutMs: 10_000,
  })
}

/** PUT /api/accounts/{provider}/{account_id}/credential — store an API key. */
export function setAccountCredential(
  provider: string,
  accountId: string,
  value: string,
): Promise<CredentialMutationResult> {
  return request<CredentialMutationResult>(
    `/api/accounts/${encodeURIComponent(provider)}/${encodeURIComponent(accountId)}/credential`,
    { method: 'PUT', body: { value }, timeoutMs: 10_000 },
  )
}

/** DELETE /api/accounts/{provider}/{account_id}/credential — clear the stored key. */
export function clearAccountCredential(
  provider: string,
  accountId: string,
): Promise<CredentialMutationResult> {
  return request<CredentialMutationResult>(
    `/api/accounts/${encodeURIComponent(provider)}/${encodeURIComponent(accountId)}/credential`,
    { method: 'DELETE', timeoutMs: 10_000 },
  )
}