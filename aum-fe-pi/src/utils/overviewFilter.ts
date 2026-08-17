import type { AccountSetting, ServiceInfo } from '../models/types'

/**
 * Overview model-visibility rules (pure, unit-testable):
 * - "Models without a connected account are not shown": a provider must have at
 *   least one configured account in settings to appear on the main panel.
 * - The user can hide specific models; hidden providers' cards are dropped.
 */

/** Provider ids that have at least one configured account. */
export function connectedProviderIds(accounts: AccountSetting[] | undefined | null): Set<string> {
  const set = new Set<string>()
  accounts?.forEach((a) => set.add(a.provider))
  return set
}

/**
 * Services whose provider has a configured account. When no account list is
 * available yet (settings not loaded) every service is kept, mirroring the
 * pre-feature behaviour.
 */
export function filterConnectedServices(
  services: ServiceInfo[],
  accounts: AccountSetting[] | undefined | null,
): ServiceInfo[] {
  const providers = connectedProviderIds(accounts)
  if (providers.size === 0) return services
  return services.filter((s) => providers.has(s.provider))
}

/** Drop services whose provider is in the hidden selection. */
export function applyHiddenModels(
  services: ServiceInfo[],
  hiddenModels: readonly string[],
): ServiceInfo[] {
  if (hiddenModels.length === 0) return services
  const hidden = new Set(hiddenModels)
  return services.filter((s) => !hidden.has(s.provider))
}

/** Providers (in settings account order, deduplicated) offered in the selector. */
export function selectableProviders(accounts: AccountSetting[] | undefined | null): string[] {
  const seen = new Set<string>()
  const list: string[] = []
  accounts?.forEach((a) => {
    if (!seen.has(a.provider)) {
      seen.add(a.provider)
      list.push(a.provider)
    }
  })
  return list
}
