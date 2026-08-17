import { createContext, useContext, useMemo } from 'react'
import { zh } from './zh'
import { en } from './en'
import { useSettingsStore } from '../stores/settingsStore'

export type Locale = 'zh' | 'en'

export interface TFunc {
  (key: string): string
  (key: string, params: Record<string, string | number>): string
}

interface I18nValue {
  locale: Locale
  t: TFunc
}

const I18nContext = createContext<I18nValue>({
  locale: 'zh',
  t: (k) => k,
})

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const language = useSettingsStore((s) => s.settings?.language)
  const locale: Locale = language === 'en' ? 'en' : 'zh'
  const dict = locale === 'en' ? en : zh

  const value = useMemo<I18nValue>(() => {
    const t: TFunc = (key: string, params?: Record<string, string | number>) => {
      let text = (dict as Record<string, string>)[key] ?? (zh as Record<string, string>)[key] ?? key
      if (params) {
        for (const [k, v] of Object.entries(params)) {
          text = text.replaceAll(`{${k}}`, String(v))
        }
      }
      return text
    }
    return { locale, t }
  }, [dict, locale])

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
}

export function useT(): TFunc {
  return useContext(I18nContext).t
}

export function useLocale(): Locale {
  return useContext(I18nContext).locale
}

export { zh as zhDict, en as enDict }