import { create } from 'zustand'
import * as api from '../api/endpoints'
import type { StatisticsData } from '../models/types'
import { ApiError } from '../api/client'

interface StatisticsState {
  data: StatisticsData | null
  loading: boolean
  error: ApiError | null
  fetch: () => Promise<boolean>
}

export const useStatisticsStore = create<StatisticsState>()((set) => ({
  data: null,
  loading: false,
  error: null,

  async fetch() {
    try {
      const data = await api.getStatistics()
      set({ data, error: null, loading: false })
      return true
    } catch (e) {
      set({ error: e as ApiError, loading: false })
      return false
    }
  },
}))