import { create } from 'zustand'
import * as api from '../api/endpoints'
import type { ProviderMetas, SettingsData } from '../models/types'
import { ApiError } from '../api/client'

interface SettingsState {
  settings: SettingsData | null
  metas: ProviderMetas | null
  loading: boolean
  error: ApiError | null
  load: () => Promise<void>
  loadProviders: () => Promise<void>
  /** Partial PUT; resolves with updated settings (or throws ApiError). */
  save: (payload: Record<string, unknown>) => Promise<SettingsData>
}

export const useSettingsStore = create<SettingsState>()((set) => ({
  settings: null,
  metas: null,
  loading: false,
  error: null,

  async load() {
    set({ loading: true })
    try {
      const settings = await api.getSettings()
      set({ settings, error: null, loading: false })
    } catch (e) {
      set({ error: e as ApiError, loading: false })
    }
  },

  async loadProviders() {
    try {
      const data = await api.getProviders()
      set({ metas: data.providers })
    } catch {
      // provider metadata is auxiliary; non-fatal
    }
  },

  async save(payload) {
    const settings = await api.putSettings(payload)
    set({ settings, error: null })
    return settings
  },
}))