import { create } from 'zustand'
import type { HealthData } from '../models/types'
import { ApiError } from '../api/client'

export type Phase = 'boot' | 'connected' | 'disconnected'

interface ConnectionState {
  phase: Phase
  health: HealthData | null
  /** timestamp of the last successful main-data fetch */
  lastDataAt: number | null
  /** any frontend data refresh in flight (poll or manual) */
  refreshing: boolean
  manualRefreshing: boolean
  /** transient notice key, e.g. 'conflict' for 409 */
  notice: string | null
  error: ApiError | null
  setHealth: (h: HealthData) => void
  setPhase: (p: Phase) => void
  setLastDataAt: (t: number) => void
  setRefreshing: (v: boolean) => void
  setManualRefreshing: (v: boolean) => void
  setNotice: (n: string | null) => void
  setError: (e: ApiError | null) => void
}

export const useConnectionStore = create<ConnectionState>()((set) => ({
  phase: 'boot',
  health: null,
  lastDataAt: null,
  refreshing: false,
  manualRefreshing: false,
  notice: null,
  error: null,
  setHealth: (health) => set({ health }),
  setPhase: (phase) => set({ phase }),
  setLastDataAt: (t) => set({ lastDataAt: t }),
  setRefreshing: (refreshing) => set({ refreshing }),
  setManualRefreshing: (manualRefreshing) => set({ manualRefreshing }),
  setNotice: (notice) => set({ notice }),
  setError: (error) => set({ error }),
}))