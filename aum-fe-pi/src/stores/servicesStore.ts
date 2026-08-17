import { create } from 'zustand'
import * as api from '../api/endpoints'
import type { ServicesData } from '../models/types'
import { ApiError } from '../api/client'
import { appendSnapshots } from '../utils/trend'

interface ServicesState {
  data: ServicesData | null
  loading: boolean
  error: ApiError | null
  /** true when a request is in flight (keeps previous data visible). */
  refreshing: boolean
  fetch: () => Promise<boolean>
}

export const useServicesStore = create<ServicesState>()((set) => ({
  data: null,
  loading: false,
  error: null,
  refreshing: false,

  async fetch() {
    if (useServicesStore.getState().refreshing) return true
    set({ refreshing: true, loading: useServicesStore.getState().data === null })
    try {
      const data = await api.getServices()
      appendSnapshots(data.services)
      set({ data, error: null, refreshing: false, loading: false })
      return true
    } catch (e) {
      set({ error: e as ApiError, refreshing: false, loading: false })
      return false
    }
  },
}))