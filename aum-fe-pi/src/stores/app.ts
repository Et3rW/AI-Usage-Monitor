import * as api from '../api/endpoints'
import { ApiError } from '../api/client'
import { useConnectionStore } from './connectionStore'
import { useServicesStore } from './servicesStore'
import { useStatisticsStore } from './statisticsStore'
import { useAlertsStore } from './alertsStore'
import { useSettingsStore } from './settingsStore'

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

let dataBusy = false
let booted = false

/**
 * Load the three main data endpoints concurrently.
 * Keeps previous data on the screen while refreshing (no blank flashes).
 */
export async function refreshData(): Promise<void> {
  if (dataBusy) return
  dataBusy = true
  const conn = useConnectionStore.getState()
  conn.setRefreshing(true)
  conn.setError(null)
  try {
    const [svcOk] = await Promise.all([
      useServicesStore.getState().fetch(),
      useStatisticsStore.getState().fetch(),
      useAlertsStore.getState().fetch(),
    ])
    if (svcOk) conn.setLastDataAt(Date.now())
  } finally {
    dataBusy = false
    useConnectionStore.getState().setRefreshing(false)
  }
}

/** GET /health, update connection phase. */
export async function checkHealth(): Promise<void> {
  const conn = useConnectionStore.getState()
  try {
    const health = await api.getHealth()
    conn.setHealth(health)
    conn.setPhase('connected')
    conn.setError(null)
  } catch (e) {
    conn.setError(e as ApiError)
    conn.setPhase('disconnected')
  }
}

/** Manual refresh: POST /api/refresh then reload data. 409 → wait for backend. */
export async function manualRefresh(): Promise<void> {
  const conn = useConnectionStore.getState()
  if (conn.phase !== 'connected' && conn.lastDataAt === null) {
    await checkHealth()
    if (useConnectionStore.getState().phase === 'connected') {
      await refreshData()
    }
    return
  }
  if (dataBusy || conn.manualRefreshing) return

  conn.setManualRefreshing(true)
  conn.setNotice(null)
  try {
    try {
      await api.postRefresh()
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        // Backend already refreshing — wait for it to finish instead of double-firing.
        conn.setNotice('conflict')
        await waitForBackendIdle()
      } else {
        throw e
      }
    }
    await refreshData()
  } catch (e) {
    // Likely the service went away mid-refresh; surface a connection error.
    conn.setError(e as ApiError)
    await checkHealth()
  } finally {
    useConnectionStore.getState().setManualRefreshing(false)
  }
}

async function waitForBackendIdle(maxAttempts = 15): Promise<void> {
  for (let i = 0; i < maxAttempts; i++) {
    try {
      const h = await api.getHealth()
      useConnectionStore.getState().setHealth(h)
      if (!h.refresh?.busy) return
    } catch {
      return
    }
    await sleep(2000)
  }
}

/* ---------------- polling ---------------- */

let timer: ReturnType<typeof setTimeout> | null = null

function intervalSeconds(): number {
  const s = useSettingsStore.getState().settings
  const base = s?.refresh_interval && s.refresh_interval >= 15 ? Math.round(s.refresh_interval) : 60
  return document.hidden ? Math.max(base, 60) : base
}

function scheduleNext(): void {
  const delayMs = intervalSeconds() * 1000
  timer = setTimeout(async () => {
    if (!document.hidden) {
      await refreshData()
      await checkHealth()
    }
    scheduleNext()
  }, delayMs)
}

/** Call once after settings are available. Re-call when refresh_interval changes. */
export function startPolling(): void {
  if (timer !== null) clearTimeout(timer)
  scheduleNext()
}

export function stopPolling(): void {
  if (timer !== null) {
    clearTimeout(timer)
    timer = null
  }
}

/** Full startup sequence. */
export async function bootstrap(): Promise<void> {
  if (booted) return
  booted = true
  // Settings first (locale / theme / interval / thresholds).
  await useSettingsStore.getState().load()
  await useSettingsStore.getState().loadProviders()
  await checkHealth()
  if (useConnectionStore.getState().phase === 'connected') {
    await refreshData()
  }
  startPolling()
}

/** After a settings save, the backend rebuilds providers and refreshes — reload everything. */
export async function reloadAfterSettingsSave(): Promise<void> {
  await useSettingsStore.getState().load()
  await useSettingsStore.getState().loadProviders()
  await refreshData()
  startPolling() // interval may have changed
}