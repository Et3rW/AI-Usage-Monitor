import { create } from 'zustand'
import * as api from '../api/endpoints'
import type { AlertsData } from '../models/types'
import { ApiError } from '../api/client'

interface AlertsState {
  data: AlertsData | null
  loading: boolean
  error: ApiError | null
  fetch: () => Promise<boolean>
}

export const useAlertsStore = create<AlertsState>()((set) => ({
  data: null,
  loading: false,
  error: null,

  async fetch() {
    try {
      const data = await api.getAlerts()
      set({ data, error: null, loading: false })
      return true
    } catch (e) {
      set({ error: e as ApiError, loading: false })
      return false
    }
  },
}))