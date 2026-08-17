import { create } from 'zustand'

/**
 * Overview model-visibility preference (purely presentational, kept locally).
 * The user picks which models (providers) appear on the main panel; this is
 * persisted in localStorage so the choice survives reloads. It is independent
 * of the backend `hidden_cards` desktop setting on purpose: the frozen backend
 * contract does not guarantee write support for that field, and the selection
 * is a view preference of this web UI only.
 */
const STORAGE_KEY = 'aum.overview.hiddenModels.v1'

function loadHidden(): string[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw) as unknown
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === 'string') : []
  } catch {
    return []
  }
}

function persist(list: string[]): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(list))
  } catch {
    // storage full / disabled — selection just won't survive reloads
  }
}

interface OverviewState {
  /** Provider ids hidden on the overview. */
  hiddenModels: string[]
  isHidden: (provider: string) => boolean
  setHidden: (provider: string, hidden: boolean) => void
  showAll: () => void
}

export const useOverviewStore = create<OverviewState>()((set, get) => ({
  hiddenModels: loadHidden(),

  isHidden: (provider) => get().hiddenModels.includes(provider),

  setHidden: (provider, hidden) => {
    const next = new Set(get().hiddenModels)
    if (hidden) next.add(provider)
    else next.delete(provider)
    const list = [...next]
    persist(list)
    set({ hiddenModels: list })
  },

  showAll: () => {
    persist([])
    set({ hiddenModels: [] })
  },
}))
