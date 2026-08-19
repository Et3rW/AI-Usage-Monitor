import { useEffect, useMemo, useRef, useState } from 'react'
import { useT } from '../i18n'
import { useSettingsStore } from '../stores/settingsStore'
import { useOverviewStore } from '../stores/overviewStore'
import { reloadAfterSettingsSave } from '../stores/app'
import { describeError } from '../utils/errors'
import { ApiError } from '../api/client'
import {
  addAccount as apiAddAccount,
  clearAccountCredential,
  getCredentialStatus,
  setAccountCredential,
} from '../api/endpoints'
import { resourceLabelKey } from '../utils/format'
import { displayNameOf } from '../utils/status'
import { Toggle } from '../components/Toggle'
import { ErrorState } from '../components/ErrorState'
import { LoadingSkeleton } from '../components/LoadingSkeleton'
import type { AccountSetting, DisplayMode, Language, SettingsData, ThemePref } from '../models/types'
import styles from './SettingsPage.module.css'

interface FormModel {
  language: Language
  theme: ThemePref
  displayMode: DisplayMode
  refreshInterval: number
  alertCooldown: number
  alertsEnabled: boolean
  thresholds: Record<string, string>
  itemSwitches: Record<string, boolean>
  startOnBoot: boolean
  minimizeToTray: boolean
}

function fromSettings(s: SettingsData): FormModel {
  return {
    language: s.language,
    theme: s.theme,
    displayMode: s.display_mode,
    refreshInterval: s.refresh_interval,
    alertCooldown: s.alert_cooldown_minutes,
    alertsEnabled: s.alerts_enabled,
    thresholds: Object.fromEntries(
      Object.entries(s.thresholds ?? {}).map(([k, v]) => [k, String(v)]),
    ),
    itemSwitches: { ...(s.alert_items_enabled ?? {}) },
    startOnBoot: s.start_on_boot ?? false,
    minimizeToTray: s.minimize_to_tray ?? false,
  }
}

export function SettingsPage() {
  const t = useT()
  const settingsStore = useSettingsStore()
  const settings = settingsStore.settings
  const metas = settingsStore.metas
  const loading = settingsStore.loading
  const error = settingsStore.error
  const hiddenModelCount = useOverviewStore((s) => s.hiddenModels.length)

  const [form, setForm] = useState<FormModel | null>(null)
  const [accounts, setAccounts] = useState<AccountSetting[]>([])
  const [accountsTouched, setAccountsTouched] = useState(false)
  const [touched, setTouched] = useState<Set<string>>(new Set())
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)
  const [toast, setToast] = useState<string | null>(null)
  const [saveError, setSaveError] = useState<string | null>(null)
  const toastTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  // ---- add-account form ----
  const [addProvider, setAddProvider] = useState('')
  const [addId, setAddId] = useState('')
  const [addName, setAddName] = useState('')
  const [addKey, setAddKey] = useState('')
  const [addErrors, setAddErrors] = useState<Record<string, string>>({})
  const [adding, setAdding] = useState(false)

  // provider|account_id -> has_credential (from GET /api/accounts/credentials)
  const [creds, setCreds] = useState<Record<string, boolean>>({})
  const [credBusy, setCredBusy] = useState<string | null>(null)

  const credKey = (a: AccountSetting) => `${a.provider}|${a.id}`

  const reloadCreds = async () => {
    try {
      const data = await getCredentialStatus()
      const next: Record<string, boolean> = {}
      for (const c of data.accounts ?? []) next[`${c.provider}|${c.account_id}`] = c.has_credential
      setCreds(next)
    } catch {
      // credential status is auxiliary — leave the map empty on failure
    }
  }

  useEffect(() => {
    if (!form && settings) {
      setForm(fromSettings(settings))
      setAccounts(settings.accounts ?? [])
      void reloadCreds()
    }
  }, [settings, form])

  useEffect(() => {
    return () => {
      if (toastTimer.current) clearTimeout(toastTimer.current)
    }
  }, [])

  const showToast = (msg: string) => {
    setToast(msg)
    if (toastTimer.current) clearTimeout(toastTimer.current)
    toastTimer.current = setTimeout(() => setToast(null), 3200)
  }

  const availableProviders = useMemo(() => {
    const used = new Set(accounts.map((a) => a.provider))
    const known = new Set(Object.keys(metas ?? {}))
    accounts.forEach((a) => known.add(a.provider))
    return [...known].filter((p) => !used.has(p))
  }, [accounts, metas])

  const mark = (key: string) =>
    setTouched((prev) => new Set(prev).add(key))

  const patch = (p: Partial<FormModel>) => setForm((f) => (f ? { ...f, ...p } : f))

  // ---------- validation ----------
  const validate = (): Record<string, string> => {
    const errs: Record<string, string> = {}
    if (touched.has('refreshInterval') && (!Number.isFinite(form?.refreshInterval) || (form?.refreshInterval ?? 0) < 15)) {
      errs.refreshInterval = t('refresh.minHint')
    }
    if (touched.has('alertCooldown') && (!Number.isFinite(form?.alertCooldown) || (form?.alertCooldown ?? -1) < 0)) {
      errs.alertCooldown = t('form.invalid')
    }
    if (touched.has('thresholds') && form) {
      for (const [k, v] of Object.entries(form.thresholds)) {
        const n = Number(v)
        if (v.trim() === '' || !Number.isFinite(n) || n < 0) errs[`threshold.${k}`] = t('form.invalid')
      }
    }
    if (accountsTouched) {
      const seen = new Set<string>()
      accounts.forEach((a, i) => {
        if (!a.id.trim()) errs[`acc.${i}.id`] = t('acct.err.idEmpty')
        const key = `${a.provider}:${a.id.trim()}`
        if (seen.has(key)) errs[`acc.${i}.dup`] = t('acct.err.dup')
        seen.add(key)
      })
    }
    return errs
  }

  // ---------- save ----------
  const onSave = async () => {
    if (!form) return
    const errs = validate()
    setFieldErrors(errs)
    setSaveError(null)
    if (Object.keys(errs).length > 0) return

    setSaving(true)
    const payload: Record<string, unknown> = {}
    if (touched.has('language')) payload.language = form.language
    if (touched.has('theme')) payload.theme = form.theme
    if (touched.has('displayMode')) payload.display_mode = form.displayMode
    if (touched.has('refreshInterval')) payload.refresh_interval = form.refreshInterval
    if (touched.has('alertCooldown')) payload.alert_cooldown_minutes = form.alertCooldown
    if (touched.has('alertsEnabled')) payload.alerts_enabled = form.alertsEnabled
    if (touched.has('thresholds')) {
      payload.thresholds = Object.fromEntries(
        Object.entries(form.thresholds).map(([k, v]) => [k, Number(v)]),
      )
    }
    if (touched.has('itemSwitches')) payload.alert_items_enabled = form.itemSwitches
    if (touched.has('startOnBoot')) payload.start_on_boot = form.startOnBoot
    if (touched.has('minimizeToTray')) payload.minimize_to_tray = form.minimizeToTray
    if (accountsTouched) payload.accounts = accounts

    try {
      const saved = await settingsStore.save(payload)
      setForm(fromSettings(saved))
      setAccounts(saved.accounts ?? [])
      setAccountsTouched(false)
      setTouched(new Set())
      setFieldErrors({})
      showToast(t('settings.saved'))
      await reloadAfterSettingsSave()
    } catch (e) {
      let msg = describeError(e, t)
      if (e instanceof ApiError) {
        const detailVals = Object.values(e.details ?? {}).filter(
          (v): v is string => typeof v === 'string',
        )
        if (detailVals.length > 0) msg = `${msg} ${detailVals.join('；')}`
      }
      setSaveError(msg)
    } finally {
      setSaving(false)
    }
  }

  // ---------- account ops ----------
  const addAccount = async () => {
    const errs: Record<string, string> = {}
    if (!addProvider) errs.provider = t('acct.err.invalidProvider')
    if (
      addProvider &&
      accounts.some((a) => a.provider === addProvider && a.id === addId.trim())
    ) {
      errs.id = t('acct.err.dup')
    }
    setAddErrors(errs)
    if (Object.keys(errs).length > 0) return

    // id/name are optional: leave them empty and the backend falls back to
    // "main" / the provider display name.
    setAdding(true)
    try {
      const added = await apiAddAccount({
        provider: addProvider,
        id: addId.trim() || undefined,
        name: addName.trim() || undefined,
        enabled: true,
        credential: addKey,
      })
      const row: AccountSetting = {
        provider: added.provider,
        id: added.account_id,
        name: added.name,
        enabled: added.enabled,
      }
      setAccounts((prev) => [...prev, row])
      setAccountsTouched(true)
      setCreds((prev) => ({ ...prev, [credKey(row)]: added.has_credential }))
      setAddId('')
      setAddName('')
      setAddKey('')
      setAddErrors({})
      showToast(t('acct.added'))
      const next = availableProviders.filter((p) => p !== addProvider)
      setAddProvider(next[0] ?? '')
      await reloadAfterSettingsSave()
    } catch (e) {
      setAddErrors({ add: describeError(e, t) })
    } finally {
      setAdding(false)
    }
  }

  const setCred = async (a: AccountSetting) => {
    const key = credKey(a)
    if (credBusy) return
    const value = window.prompt(t('acct.credPrompt', { name: a.name, provider: a.provider, id: a.id }))
    if (value === null) return
    const trimmed = value.trim()
    if (!trimmed) return
    setCredBusy(key)
    try {
      const res = await setAccountCredential(a.provider, a.id, trimmed)
      setCreds((prev) => ({ ...prev, [key]: res.has_credential }))
      showToast(t('acct.credSaved'))
    } catch (e) {
      showToast(describeError(e, t))
    } finally {
      setCredBusy(null)
    }
  }

  const clearCred = async (a: AccountSetting) => {
    const key = credKey(a)
    if (credBusy) return
    if (!window.confirm(t('acct.credClearConfirm', { name: a.name, provider: a.provider, id: a.id }))) return
    setCredBusy(key)
    try {
      const res = await clearAccountCredential(a.provider, a.id)
      setCreds((prev) => ({ ...prev, [key]: res.has_credential }))
      showToast(t('acct.credCleared'))
    } catch (e) {
      showToast(describeError(e, t))
    } finally {
      setCredBusy(null)
    }
  }

  const removeAccount = (a: AccountSetting) => {
    if (!window.confirm(t('acct.deleteConfirm', { name: a.name, provider: a.provider, id: a.id }))) return
    setAccounts((prev) => prev.filter((x) => !(x.provider === a.provider && x.id === a.id)))
    setAccountsTouched(true)
  }

  // ---------- render ----------
  if (loading && !settings) {
    return (
      <div className="page">
        <h1 className="pageTitle">{t('settings.title')}</h1>
        <LoadingSkeleton count={2} />
      </div>
    )
  }

  if (!settings && error) {
    return (
      <div className="page">
        <ErrorState
          title={t('settings.title')}
          message={describeError(error, t)}
          actions={
            <button className="btn btn-primary" onClick={() => void settingsStore.load()}>
              {t('common.retry')}
            </button>
          }
        />
      </div>
    )
  }

  if (!settings || !form) return null

  const thresholdKeys = Object.keys(form.thresholds)
  const itemKeys = Object.keys(form.itemSwitches)

  return (
    <div className="page">
      <div className="pageHeader">
        <h1 className="pageTitle">{t('settings.title')}</h1>
        <button className="btn btn-primary" onClick={() => void onSave()} disabled={saving}>
          {saving ? t('settings.saving') : t('settings.save')}
        </button>
      </div>

      {saveError && <div className="noticeBar noticeBar-critical">{saveError}</div>}
      {Object.keys(fieldErrors).length > 0 && (
        <div className="noticeBar noticeBar-warn">{t('form.invalid')}</div>
      )}
      {toast && <div className={styles.toast}>{toast}</div>}

      {/* ---- general ---- */}
      <section className={styles.section}>
        <h2 className="sectionTitle">{t('settings.group.general')}</h2>
        <div className={styles.group}>
          <div className={styles.field}>
            <label className="field-label">{t('gen.language')}</label>
            <select
              className="text-input"
              value={form.language}
              onChange={(e) => {
                patch({ language: e.target.value as Language })
                mark('language')
              }}
            >
              <option value="zh">{t('lang.zh')}</option>
              <option value="en">{t('lang.en')}</option>
            </select>
          </div>
          <div className={styles.field}>
            <label className="field-label">{t('gen.theme')}</label>
            <select
              className="text-input"
              value={form.theme}
              onChange={(e) => {
                patch({ theme: e.target.value as ThemePref })
                mark('theme')
              }}
            >
              <option value="system">{t('theme.system')}</option>
              <option value="light">{t('theme.light')}</option>
              <option value="dark">{t('theme.dark')}</option>
            </select>
          </div>
          <div className={styles.field}>
            <label className="field-label">{t('gen.displayMode')}</label>
            <select
              className="text-input"
              value={form.displayMode}
              onChange={(e) => {
                patch({ displayMode: e.target.value as DisplayMode })
                mark('displayMode')
              }}
            >
              <option value="bar">{t('mode.bar')}</option>
              <option value="percent">{t('mode.percent')}</option>
            </select>
          </div>
        </div>
      </section>

      {/* ---- refresh ---- */}
      <section className={styles.section}>
        <h2 className="sectionTitle">{t('settings.group.refresh')}</h2>
        <div className={styles.group}>
          <div className={styles.field}>
            <label className="field-label">{t('refresh.interval')}（{t('refresh.unitSeconds')}）</label>
            <input
              className={`text-input ${fieldErrors.refreshInterval ? 'is-invalid' : ''}`}
              type="number"
              min={15}
              step={15}
              value={form.refreshInterval}
              onChange={(e) => {
                patch({ refreshInterval: Number(e.target.value) })
                mark('refreshInterval')
              }}
            />
            {fieldErrors.refreshInterval && (
              <div className="field-error">{fieldErrors.refreshInterval}</div>
            )}
            <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>
              {t('refresh.minHint')}
            </div>
          </div>
          <div className={styles.field}>
            <label className="field-label">{t('refresh.status')}</label>
            <div className={styles.staticValue}>
              {t('refresh.statusOn', {
                s: Math.round(settings.refresh_interval >= 15 ? settings.refresh_interval : 60),
              })}
            </div>
          </div>
        </div>
      </section>

      {/* ---- alerts ---- */}
      <section className={styles.section}>
        <h2 className="sectionTitle">{t('settings.group.alerts')}</h2>
        <div className={styles.group}>
          <div className={styles.toggleRow}>
            <div>
              <div className={styles.toggleLabel}>{t('alert.master')}</div>
            </div>
            <Toggle
              checked={form.alertsEnabled}
              onChange={(v) => {
                patch({ alertsEnabled: v })
                mark('alertsEnabled')
              }}
            />
          </div>
          <div className={styles.field} style={{ maxWidth: 220 }}>
            <label className="field-label">
              {t('alert.cooldown')}（{t('alert.cooldownUnit')}）
            </label>
            <input
              className={`text-input ${fieldErrors.alertCooldown ? 'is-invalid' : ''}`}
              type="number"
              min={0}
              step={1}
              value={form.alertCooldown}
              onChange={(e) => {
                patch({ alertCooldown: Number(e.target.value) })
                mark('alertCooldown')
              }}
            />
            {fieldErrors.alertCooldown && <div className="field-error">{fieldErrors.alertCooldown}</div>}
          </div>
          <div className={styles.subList}>
            <div className={styles.subListHead}>
              <span>{t('alert.thresholds')}</span>
              <span className="muted" style={{ fontSize: 11.5 }}>
                {t('alert.thresholdHint')}
              </span>
            </div>
            {thresholdKeys.length === 0 && <div className="muted">{t('common.noData')}</div>}
            <div className={styles.thresholdGrid}>
              {thresholdKeys.map((k) => {
                const [provider, resource] = k.split('.')
                const label = displayNameOf(provider, '', undefined, metas)
                return (
                  <div key={k} className={styles.thresholdRow}>
                    <span className={styles.thresholdLabel}>
                      {label} · {resourceLabelKey(resource) ? t(resourceLabelKey(resource)!) : resource}
                    </span>
                    <input
                      className={`text-input ${fieldErrors[`threshold.${k}`] ? 'is-invalid' : ''}`}
                      style={{ width: 110 }}
                      type="number"
                      min={0}
                      step={0.5}
                      value={form.thresholds[k] ?? ''}
                      onChange={(e) => {
                        patch({
                          thresholds: { ...form.thresholds, [k]: e.target.value },
                        })
                        mark('thresholds')
                      }}
                    />
                  </div>
                )
              })}
            </div>
          </div>
          <div className={styles.subList}>
            <div className={styles.subListHead}>
              <span>{t('alert.itemSwitches')}</span>
              <span className="muted" style={{ fontSize: 11.5 }}>
                {t('alert.itemSwitchesHint')}
              </span>
            </div>
            {itemKeys.length === 0 && <div className="muted">{t('common.noData')}</div>}
            <div className={styles.itemList}>
              {itemKeys.map((k) => {
                const [provider, resource] = k.split('.')
                const label = displayNameOf(provider, '', undefined, metas)
                return (
                  <div key={k} className={styles.itemRow}>
                    <span className={styles.itemLabel}>
                      {label} · {resourceLabelKey(resource) ? t(resourceLabelKey(resource)!) : resource}
                    </span>
                    <Toggle
                      checked={form.itemSwitches[k] ?? true}
                      onChange={(v) => {
                        patch({ itemSwitches: { ...form.itemSwitches, [k]: v } })
                        mark('itemSwitches')
                      }}
                    />
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      </section>

      {/* ---- accounts ---- */}
      <section className={styles.section}>
        <h2 className="sectionTitle">{t('settings.group.accounts')}</h2>
        <div className={styles.group}>
          <div className={styles.accountList}>
            {accounts.map((a) => (
              <div key={`${a.provider}:${a.id}`} className={styles.accountRow}>
                <div className={styles.accountInfo}>
                  <span className={styles.accountProvider}>
                    {displayNameOf(a.provider, a.id, a.name, metas)}
                  </span>
                  <span className="mono">{a.provider} · {a.id}</span>
                </div>
                <div className={styles.accountOps}>
                  <span
                    className={`${styles.credBadge} ${
                      creds[credKey(a)] ? styles.credSet : styles.credMissing
                    }`}
                  >
                    {creds[credKey(a)] ? t('acct.credSet') : t('acct.credMissing')}
                  </span>
                  <button
                    className="btn"
                    style={{ padding: '6px 9px' }}
                    disabled={credBusy !== null}
                    onClick={() => void (creds[credKey(a)] ? clearCred(a) : setCred(a))}
                    title={creds[credKey(a)] ? t('acct.credClearBtn') : t('acct.credSetBtn')}
                  >
                    {creds[credKey(a)] ? t('acct.credClearBtn') : t('acct.credSetBtn')}
                  </button>
                  <input
                    className="text-input"
                    style={{ width: 160 }}
                    value={a.name}
                    placeholder={t('acct.name')}
                    onChange={(e) => {
                      setAccounts((prev) =>
                        prev.map((x) => (x === a ? { ...x, name: e.target.value } : x)),
                      )
                      setAccountsTouched(true)
                    }}
                  />
                  <label className={styles.enableLabel}>
                    <span>{t('acct.enabled')}</span>
                    <Toggle
                      checked={a.enabled}
                      onChange={(v) => {
                        setAccounts((prev) =>
                          prev.map((x) => (x === a ? { ...x, enabled: v } : x)),
                        )
                        setAccountsTouched(true)
                      }}
                    />
                  </label>
                  <button
                    className="btn btn-danger"
                    style={{ padding: '6px 9px' }}
                    onClick={() => removeAccount(a)}
                    title={t('acct.delete')}
                  >
                    {t('acct.delete')}
                  </button>
                </div>
              </div>
            ))}
            {accounts.length === 0 && <div className="muted">{t('overview.emptyAccounts.title')}</div>}
          </div>

          {/* add account */}
          <div className={styles.addBlock}>
            <div className={styles.addHead}>{t('acct.add')}</div>
            {availableProviders.length === 0 ? (
              <div className="muted" style={{ fontSize: 12.5 }}>
                {t('acct.allConfigured')}
              </div>
            ) : (
              <div className={styles.addRow}>
                <select
                  className={`text-input ${addErrors.provider ? 'is-invalid' : ''}`}
                  style={{ width: 190 }}
                  value={addProvider}
                  onChange={(e) => {
                    const p = e.target.value
                    setAddProvider(p)
                    // Pre-fill id/name with the provider display name; the
                    // user can still edit either field.
                    const display = p ? (metas?.[p]?.name ?? p) : ''
                    setAddId(display)
                    setAddName(display)
                  }}
                >
                  <option value="">{t('acct.provider')}…</option>
                  {availableProviders.map((p) => (
                    <option key={p} value={p}>
                      {metas?.[p]?.name ?? p}
                    </option>
                  ))}
                </select>
                <input
                  className={`text-input ${addErrors.id ? 'is-invalid' : ''}`}
                  style={{ width: 140 }}
                  placeholder={t('acct.id')}
                  value={addId}
                  onChange={(e) => setAddId(e.target.value)}
                />
                <input
                  className={`text-input ${addErrors.name ? 'is-invalid' : ''}`}
                  style={{ width: 180 }}
                  placeholder={t('acct.name')}
                  value={addName}
                  onChange={(e) => setAddName(e.target.value)}
                />
                <input
                  className="text-input"
                  style={{ width: 260 }}
                  type="password"
                  placeholder={t('acct.key')}
                  value={addKey}
                  onChange={(e) => setAddKey(e.target.value)}
                />
                <button className="btn" onClick={() => void addAccount()} disabled={adding}>
                  {adding ? t('settings.saving') : t('acct.add')}
                </button>
              </div>
            )}
            {Object.values(addErrors).length > 0 && (
              <div className="field-error">{Object.values(addErrors)[0]}</div>
            )}
          </div>
        </div>
      </section>

      {/* ---- desktop ---- */}
      <section className={styles.section}>
        <h2 className="sectionTitle">{t('settings.group.desktop')}</h2>
        <div className={styles.group}>
          <div className="muted" style={{ fontSize: 12, marginBottom: 4 }}>
            {t('desktop.note')}
          </div>
          <div className={styles.toggleRow}>
            <div className={styles.toggleLabel}>{t('desktop.boot')}</div>
            <Toggle
              checked={form.startOnBoot}
              onChange={(v) => {
                patch({ startOnBoot: v })
                mark('startOnBoot')
              }}
            />
          </div>
          <div className={styles.toggleRow}>
            <div className={styles.toggleLabel}>{t('desktop.tray')}</div>
            <Toggle
              checked={form.minimizeToTray}
              onChange={(v) => {
                patch({ minimizeToTray: v })
                mark('minimizeToTray')
              }}
            />
          </div>
          <div className={styles.toggleRow}>
            <div>
              <div className={styles.toggleLabel}>{t('desktop.hiddenCards')}</div>
              <div className="muted" style={{ fontSize: 12, marginTop: 2 }}>
                {t('desktop.hiddenHint')}
              </div>
            </div>
            <span className="muted" style={{ fontSize: 12.5 }}>
              {t('desktop.hiddenCount', { n: hiddenModelCount })}
            </span>
          </div>
        </div>
      </section>

      <div className={styles.footer}>
        <button className="btn btn-primary" onClick={() => void onSave()} disabled={saving}>
          {saving ? t('settings.saving') : t('settings.save')}
        </button>
      </div>
    </div>
  )
}