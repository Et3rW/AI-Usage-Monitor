/** Domain models mirroring the frozen backend contract. */

export interface ApiErrorBody {
  code: string
  message: string
  details?: Record<string, unknown>
}

export interface ApiEnvelope<T> {
  ok: boolean
  data: T | null
  error: ApiErrorBody | null
}

export type ServiceStatus = 'ok' | 'warning' | 'error' | 'unavailable' | 'disabled'
export type RecordStatus = 'ok' | 'warning' | 'error' | 'unavailable'
export type ResourceKind = 'percent' | 'money' | 'state' | 'unknown'

export interface RefreshMeta {
  started_at?: string | null
  finished_at?: string | null
  last_refresh_at?: string | null
  elapsed_ms?: number | null
  refresh_count?: number
  busy?: boolean
  error?: string | null
}

export interface HealthData {
  status: string
  version: string
  service_ready: boolean
  refresh: RefreshMeta
}

export interface ResourceMeta {
  description?: string
  official_status?: string
  source?: string
  currency?: string
}

export interface UsageRecord {
  provider: string
  account: string
  account_id: string
  resource: string
  used?: number | null
  limit?: number | null
  remaining?: number | null
  percentage?: number | null
  reset_at?: string | null
  updated_at?: string | null
  status: RecordStatus
  error?: string | null
  meta?: ResourceMeta
}

export interface ServiceInfo {
  provider: string
  account_id: string
  account: string
  enabled: boolean
  status: ServiceStatus
  error?: string | null
  records: UsageRecord[]
}

export interface ServicesData {
  updated_at: string
  refresh: RefreshMeta
  services: ServiceInfo[]
}

export interface ServiceStatusCounts {
  ok?: number
  warning?: number
  error?: number
  unavailable?: number
  disabled?: number
}

export interface StatisticsData {
  updated_at: string
  refresh: RefreshMeta
  summary: {
    services_registered: number
    services_enabled: number
    service_status: ServiceStatusCounts
    records_total: number
    records_by_status: Partial<Record<RecordStatus, number>>
    provider_failures: number
    active_alerts: number
    alert_history_size: number
  }
  usage: {
    worst_remaining_percent: {
      provider: string
      account_id: string
      resource: string
      remaining_percent: number
    } | null
    lowest_balance: {
      provider: string
      account_id: string
      resource: string
      remaining: number
      currency?: string
    } | null
  }
  by_provider: {
    provider: string
    account_id: string
    account: string
    enabled: boolean
    status: ServiceStatus
    records: number
  }[]
}

export interface AccountSetting {
  provider: string
  id: string
  name: string
  enabled: boolean
}

/** Per-account credential presence from GET /api/accounts/credentials. */
export interface AccountCredentialStatus {
  provider: string
  account_id: string
  has_credential: boolean
}

export interface AccountsCredentialsData {
  accounts: AccountCredentialStatus[]
}

/** Result of adding an account via POST /api/accounts. */
export interface AddedAccount {
  provider: string
  account_id: string
  name: string
  enabled: boolean
  has_credential: boolean
}

/** Result of setting/clearing a credential via /api/accounts/.../credential. */
export interface CredentialMutationResult {
  provider: string
  account_id: string
  has_credential: boolean
}

export type Language = 'zh' | 'en'
export type ThemePref = 'dark' | 'light' | 'system'
export type DisplayMode = 'bar' | 'percent'

export interface SettingsData {
  language: Language
  display_mode: DisplayMode
  theme: ThemePref
  start_on_boot?: boolean
  minimize_to_tray?: boolean
  hidden_cards?: string[]
  alerts_enabled: boolean
  refresh_interval: number
  alert_cooldown_minutes: number
  thresholds: Record<string, number>
  alert_items_enabled: Record<string, boolean>
  accounts: AccountSetting[]
  active_accounts?: Record<string, string>
  removed_providers?: string[]
}

export interface AlertItem {
  provider: string
  account_id: string
  resource: string
  value: number
  kind: 'numeric' | 'state'
}

export interface AlertHistoryItem {
  provider?: string
  account_id?: string
  resource?: string
  title?: string
  message?: string
  triggered_at?: string | null
  [key: string]: unknown
}

export interface AlertsData {
  enabled: boolean
  cooldown_minutes: number
  active: AlertItem[]
  history: AlertHistoryItem[]
}

export type ResourceKindTuple = [resource: string, kind: 'percent' | 'money' | 'state']

export interface ProviderMeta {
  name: string
  default_enabled: boolean
  default_accounts: { id: string; name?: string | null; enabled: boolean }[]
  resources: ResourceKindTuple[]
  threshold_defaults: Record<string, number>
  credential_hint?: string
  env_keys?: string[]
}

export type ProviderMetas = Record<string, ProviderMeta>

export interface ProvidersData {
  providers: ProviderMetas
}

export interface RefreshResult {
  updated_at?: string
  refresh: RefreshMeta
  records?: number
  failures?: number
}

/** Local trend snapshot (kept in localStorage). */
export interface TrendPoint {
  t: number // epoch ms
  provider: string
  account_id: string
  resource: string
  remaining: number | null
  percentage: number | null // used-percent as returned by backend
  status: string
}