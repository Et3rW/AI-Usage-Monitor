import { ApiError } from '../api/client'
import type { TFunc } from '../i18n'

/** Turn any thrown value into a user-facing message (Chinese/English per locale). */
export function describeError(e: unknown, t: TFunc): string {
  if (e instanceof ApiError) {
    const key = `err.${e.code}`
    const known = t(key)
    if (known !== key) return known
    return t('err.generic', { message: e.message })
  }
  return t('err.generic', { message: String(e) })
}

export function isNetworkError(e: unknown): boolean {
  return e instanceof ApiError && e.code === 'NETWORK_ERROR'
}