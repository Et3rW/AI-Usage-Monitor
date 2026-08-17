import type { ApiEnvelope } from '../models/types'

/**
 * Base address of the local monitoring service.
 * Overridable via VITE_API_BASE; defaults to same-origin (relative) so the
 * desktop shell always talks to the service that served the page, whatever
 * port it landed on.
 */
export const API_BASE =
  (import.meta.env.VITE_API_BASE as string | undefined)?.replace(/\/+$/, '') ??
  ''

export const API_BASE_URL = API_BASE

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: Record<string, unknown>

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> = {},
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

interface RequestInit2 {
  method?: string
  body?: unknown
  timeoutMs?: number
}

/**
 * Unified HTTP layer: checks both the HTTP status and the envelope `ok`
 * field, normalises failures into structured ApiError instances.
 * Never surfaces raw backend stack traces.
 */
export async function request<T>(path: string, init: RequestInit2 = {}): Promise<T> {
  const controller = new AbortController()
  const timeoutMs = init.timeoutMs ?? 20_000
  const timer = setTimeout(() => controller.abort(), timeoutMs)

  let resp: Response
  try {
    resp = await fetch(API_BASE + path, {
      method: init.method ?? 'GET',
      headers: { 'Content-Type': 'application/json' },
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
      signal: controller.signal,
    })
  } catch (cause) {
    throw new ApiError(0, 'NETWORK_ERROR', 'network failure', { cause: String(cause) })
  } finally {
    clearTimeout(timer)
  }

  let env: ApiEnvelope<T> | null = null
  const raw = await resp.text()
  if (raw) {
    try {
      env = JSON.parse(raw) as ApiEnvelope<T>
    } catch {
      env = null
    }
  }

  if (!resp.ok || !env || env.ok !== true || env.data === null) {
    const err = env?.error
    if (err) {
      throw new ApiError(
        resp.status,
        err.code,
        err.message ?? `HTTP ${resp.status}`,
        (err.details ?? {}) as Record<string, unknown>,
      )
    }
    throw new ApiError(resp.status, `HTTP_${resp.status}`, `HTTP ${resp.status}`, {})
  }
  return env.data
}