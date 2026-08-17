"""Lightweight zh/en localization for the GUI.

Every user-visible string lives here.  ``Translator.t(key, **fmt)`` returns
the string for the current language; missing keys fall back to zh, then to
the key itself (so a missing translation never crashes the UI).
"""

from __future__ import annotations

STRINGS: dict[str, dict[str, str]] = {
    "zh": {
        # generic
        "app.title": "AI Usage Monitor",
        "app.tagline": "AI 服务额度监控",
        "status.ok": "正常",
        "status.warning": "警告",
        "status.error": "错误",
        "status.unavailable": "无法获取",
        "status.disabled": "未连接",
        "common.yes": "是",
        "common.no": "否",
        "common.ok": "确定",
        "common.cancel": "取消",
        "common.close": "关闭",
        "common.save": "保存",
        "common.add": "添加",
        "common.delete": "删除",
        "common.edit": "编辑",
        "common.enabled": "已启用",
        "common.disabled": "已禁用",
        "common.unknown": "未知",
        "common.account": "账户",
        "common.provider": "服务",
        "common.language": "语言",
        "common.not_set": "未设置",
        "common.minutes": "分钟",
        "common.seconds": "秒",
        "common.currency_cny": "CNY",
        "common.currency_usd": "USD",

        # main window
        "main.refresh": "立即刷新",
        "main.refresh_btn": "⟳ 立即刷新",
        "main.settings_btn": "⚙ 设置",
        "main.help_btn": "? 使用说明",
        "main.refreshing": "刷新中…",
        "main.settings": "设置",
        "main.help": "使用说明",
        "main.overview": "我的 AI 额度",
        "main.hero_lowest": "最低剩余",
        "main.hero_all_ok": "全部正常",
        "main.hero_warning_n": "{n} 项预警",
        "main.hero_error_n": "{n} 个错误",
        "main.hero_unavailable_n": "{n} 个不可用",
        "main.hero_services": "共 {n} 个服务",
        "main.details": "额度明细",
        "main.last_update": "最后更新: {when}",
        "main.last_update_failed": "最后更新: {when}  ⚠ 上次刷新失败",
        "main.refreshed_at": "(刷新于 {when})",
        "main.auto_refresh_off": "自动刷新: 已关闭",
        "main.auto_refresh_on": "自动刷新: 每 {interval} 秒 · 下次 {countdown} 秒",
        "main.no_accounts": "还没有连接的账户。点击“设置”→“账户”添加你的 AI 服务。",
        "main.onboarding.title": "连接你的第一个 AI 服务",
        "main.onboarding.text": "添加后,主窗口会实时显示每个服务的额度/余额、剩余百分比与重置时间,"
                                "额度偏低时会通过 Windows 通知提醒你。",
        "main.onboarding.add_go": "添加 OpenCode Go",
        "main.onboarding.add_zen": "添加 OpenCode Zen",
        "main.onboarding.more_models": "更多模型…",
        "main.remaining_pct": "剩余 {pct}",
        "main.reset_at": "重置: {when}",
        "main.view_details": "查看详情",
        "main.errors_none": "暂无错误",
        "main.errors_n": "错误信息 ({n})",
        "main.errors_title": "错误信息",
        "main.updated_at": "数据更新于 {when}",
        "main.account_selector": "账户:",
        "main.connection_lost": "连接失败",
        "main.no_visible_services": "主面板暂无可显示的服务。未连接的服务不会出现在主面板;"
                                    "已连接的服务可在“设置”→“账户”中切换主面板显示。",

        # detail dialog
        "detail.title": "{account} — 额度详情",
        "detail.resource": "额度窗口",
        "detail.used": "已用",
        "detail.limit": "总额度",
        "detail.remaining": "剩余",
        "detail.percentage": "占比",
        "detail.reset": "重置时间",
        "detail.status": "状态",
        "detail.error": "错误信息",
        "detail.meta": "补充信息",
        "detail.no_data": "该账户暂无数据(可能是凭据缺失或服务暂时无法访问)。",
        "detail.fetch_failed": "无法获取额度(不代表额度为 0)",
        "detail.billing_url": "充值/账单: {url}",

        # quick panel (tray single-click)
        "panel.title": "AI 额度速览",
        "panel.open": "打开主窗口",
        "panel.refresh": "刷新",
        "panel.no_data": "暂无数据,请稍后刷新",
        "panel.hint": "悬停托盘图标: 速览 · 双击: 打开/隐藏主窗口",

        # tray
        "tray.show": "打开主窗口",
        "tray.refresh": "立即刷新",
        "tray.settings": "设置…",
        "tray.help": "使用说明…",
        "tray.quit": "退出",
        "tray.activate": "查看额度",
        "tray.offline": "未连接",

        # settings window
        "settings.title": "设置 — AI Usage Monitor",
        "settings.tab.general": "通用",
        "settings.tab.alerts": "额度预警",
        "settings.tab.accounts": "账户",
        "settings.general.language": "界面语言 / Language",
        "settings.general.lang_zh": "中文",
        "settings.general.lang_en": "English",
        "settings.general.display_mode": "额度显示方式",
        "settings.general.mode_bar": "进度条",
        "settings.general.mode_percent": "百分比",
        "settings.general.theme": "主题外观",
        "settings.theme.dark": "深色",
        "settings.theme.light": "浅色",
        "settings.theme.system": "跟随系统",
        "settings.general.refresh_interval": "自动刷新间隔(秒, 最少 15)",
        "settings.general.start_on_boot": "开机自动启动",
        "settings.general.minimize_to_tray": "关闭主窗口时最小化到托盘(不退出)",
        "settings.general.alerts_master": "启用额度预警通知",
        "settings.general.alert_cooldown": "同一项预警的最短间隔(分钟)",
        "settings.general.saved": "设置已保存并立即生效",
        "settings.general.save_error": "设置保存失败: {error}",
        "settings.general.autostart_failed": "无法修改开机自启(注册表写入失败): {error}",
        "settings.general.about": "关于",
        "settings.general.about_text": "AI Usage Monitor {version}\n"
                                       "监控 AI 服务额度/余额的 Windows 桌面工具。\n"
                                       "凭据仅保存在本机,不会上传或显示。",
        "settings.alerts.explain": "当额度低于阈值时,通过 Windows 通知提醒你。"
                                   "百分比型(如 OpenCode Go): 剩余低于该百分比时提醒;"
                                   "金额型(如 DeepSeek): 余额低于该金额时提醒;"
                                   "状态型(如 OpenCode Zen): 余额不足时提醒。"
                                   "每一项可单独启用/停用,阈值可以为负数(如余额透支时提醒)。"
                                   "同一条目在恢复前不会反复提醒。",
        "settings.alerts.item": "预警项",
        "settings.alerts.enable": "启用",
        "settings.alerts.threshold": "阈值",
        "settings.alerts.unit": "单位",
        "settings.alerts.pct": "%(剩余)",
        "settings.alerts.money": "金额",
        "settings.alerts.state": "不足即提醒",
        "settings.alerts.disabled": "预警已关闭(勾选“通用”页的启用开关)",
        "settings.alerts.no_thresholds": "暂无可配置的预警项。",
        "settings.accounts.explain": "在这里添加、连接或断开你的 AI 服务账户。"
                                     "每个账户的 API Key 只保存在本机凭据库,"
                                     "不会显示在界面或上传到任何地方。",
        "settings.accounts.list": "已连接账户",
        "settings.accounts.credential": "凭据",
        "settings.accounts.set": "已设置",
        "settings.accounts.missing": "未设置",
        "settings.accounts.actions": "操作",
        "settings.accounts.connect": "连接",
        "settings.accounts.disconnect": "断开",
        "settings.accounts.switch": "设为当前",
        "settings.accounts.current": "当前",
        "settings.accounts.add": "添加账户…",
        "settings.accounts.add_title": "添加账户",
        "settings.accounts.add_provider": "AI 服务",
        "settings.accounts.add_name": "账户名称(可选)",
        "settings.accounts.add_key": "API Key / 凭据",
        "settings.accounts.add_key_placeholder": "粘贴 API Key(留空则使用环境变量)",
        "settings.accounts.add_btn": "添加并连接",
        "settings.accounts.duplicate": "该账户已存在",
        "settings.accounts.delete_confirm": "确定删除账户“{name}”?数据将不再监控。",
        "settings.accounts.delete_credential": "是否同时删除本机保存的凭据?",
        "settings.accounts.credential_dialog_title": "凭据 — {account}",
        "settings.accounts.credential_explain": "凭据只写入本机凭据库(%LOCALAPPDATA%\\AIUsageMonitor\\credentials.env),"
                                               "仅用于向服务方 API 鉴权,不会显示、记录或上传。",
        "settings.accounts.credential_saved": "凭据已保存",
        "settings.accounts.empty": "没有账户。点击“添加账户”连接第一个 AI 服务。",
        "settings.accounts.hint": "如何获取凭据: 见“使用说明”。",
        "settings.accounts.dashboard": "主面板",
        "settings.accounts.show": "显示",
        "settings.accounts.hide": "隐藏",
        "settings.accounts.toggle_dashboard": "切换主面板显示",
        "settings.accounts.dashboard_hint": "主面板只显示“显示”的服务;“隐藏”的服务仍会监控与预警,只是不在主窗口展示。"
                                            "未连接的服务不会出现在主面板。",
        "settings.close": "关闭",

        # help window
        "help.title": "使用说明 — AI Usage Monitor",
    },
    "en": {
        # generic
        "app.title": "AI Usage Monitor",
        "app.tagline": "AI service usage monitor",
        "status.ok": "OK",
        "status.warning": "Warning",
        "status.error": "Error",
        "status.unavailable": "Unavailable",
        "status.disabled": "Disconnected",
        "common.yes": "Yes",
        "common.no": "No",
        "common.ok": "OK",
        "common.cancel": "Cancel",
        "common.close": "Close",
        "common.save": "Save",
        "common.add": "Add",
        "common.delete": "Delete",
        "common.edit": "Edit",
        "common.enabled": "Enabled",
        "common.disabled": "Disabled",
        "common.unknown": "Unknown",
        "common.account": "Account",
        "common.provider": "Service",
        "common.language": "Language",
        "common.not_set": "Not set",
        "common.minutes": "minutes",
        "common.seconds": "seconds",
        "common.currency_cny": "CNY",
        "common.currency_usd": "USD",

        # main window
        "main.refresh": "Refresh",
        "main.refresh_btn": "⟳ Refresh",
        "main.settings_btn": "⚙ Settings",
        "main.help_btn": "? Help",
        "main.refreshing": "Refreshing…",
        "main.settings": "Settings",
        "main.help": "How to use",
        "main.overview": "My AI quota",
        "main.hero_lowest": "Lowest remaining",
        "main.hero_all_ok": "All healthy",
        "main.hero_warning_n": "{n} warnings",
        "main.hero_error_n": "{n} errors",
        "main.hero_unavailable_n": "{n} unavailable",
        "main.hero_services": "{n} services",
        "main.details": "Quota details",
        "main.last_update": "Last update: {when}",
        "main.last_update_failed": "Last update: {when}  ⚠ last refresh failed",
        "main.refreshed_at": "(refreshed {when})",
        "main.auto_refresh_off": "Auto-refresh: off",
        "main.auto_refresh_on": "Auto-refresh: every {interval}s · next in {countdown}s",
        "main.no_accounts": "No accounts connected yet. Open Settings → Accounts to add your AI service.",
        "main.onboarding.title": "Connect your first AI service",
        "main.onboarding.text": "Once added, the main window shows each service's "
                                "quota/balance, remaining percent and reset time "
                                "in real time, and alerts you via Windows "
                                "notifications when quota runs low.",
        "main.onboarding.add_go": "Add OpenCode Go",
        "main.onboarding.add_zen": "Add OpenCode Zen",
        "main.onboarding.more_models": "More models…",
        "main.remaining_pct": "Remaining {pct}",
        "main.reset_at": "Resets: {when}",
        "main.view_details": "Details",
        "main.errors_none": "No errors",
        "main.errors_n": "Errors ({n})",
        "main.errors_title": "Errors",
        "main.updated_at": "Data updated {when}",
        "main.account_selector": "Account:",
        "main.connection_lost": "Connection failed",
        "main.no_visible_services": "Nothing to show on the dashboard. Disconnected "
                                    "services are hidden; use Settings → Accounts to "
                                    "show/hide connected services.",

        # detail dialog
        "detail.title": "{account} — quota details",
        "detail.resource": "Quota window",
        "detail.used": "Used",
        "detail.limit": "Limit",
        "detail.remaining": "Remaining",
        "detail.percentage": "Percent",
        "detail.reset": "Resets at",
        "detail.status": "Status",
        "detail.error": "Error",
        "detail.meta": "Extra info",
        "detail.no_data": "No data for this account yet (missing credential or service temporarily unreachable).",
        "detail.fetch_failed": "Could not fetch quota (this does NOT mean the quota is 0)",
        "detail.billing_url": "Billing/top-up: {url}",

        # quick panel (tray single-click)
        "panel.title": "AI usage at a glance",
        "panel.open": "Open main window",
        "panel.refresh": "Refresh",
        "panel.no_data": "No data yet — refresh shortly",
        "panel.hint": "Hover tray icon: glance · Double-click: open/hide main window",

        # tray
        "tray.show": "Open main window",
        "tray.refresh": "Refresh now",
        "tray.settings": "Settings…",
        "tray.help": "How to use…",
        "tray.quit": "Quit",
        "tray.activate": "View quota",
        "tray.offline": "Not connected",

        # settings window
        "settings.title": "Settings — AI Usage Monitor",
        "settings.tab.general": "General",
        "settings.tab.alerts": "Alerts",
        "settings.tab.accounts": "Accounts",
        "settings.general.language": "Language",
        "settings.general.lang_zh": "中文",
        "settings.general.lang_en": "English",
        "settings.general.display_mode": "Quota display",
        "settings.general.mode_bar": "Progress bar",
        "settings.general.mode_percent": "Percentage",
        "settings.general.theme": "Theme",
        "settings.theme.dark": "Dark",
        "settings.theme.light": "Light",
        "settings.theme.system": "Follow system",
        "settings.general.refresh_interval": "Auto-refresh interval (seconds, min 15)",
        "settings.general.start_on_boot": "Start automatically with Windows",
        "settings.general.minimize_to_tray": "Closing the window minimizes to tray (app keeps running)",
        "settings.general.alerts_master": "Enable quota alerts",
        "settings.general.alert_cooldown": "Min. minutes between alerts for the same item",
        "settings.general.saved": "Settings saved and applied immediately",
        "settings.general.save_error": "Failed to save settings: {error}",
        "settings.general.autostart_failed": "Could not change autostart (registry write failed): {error}",
        "settings.general.about": "About",
        "settings.general.about_text": "AI Usage Monitor {version}\n"
                                       "A Windows desktop app that watches your AI "
                                       "service quotas and balances.\n"
                                       "Credentials are stored locally only — never "
                                       "uploaded or displayed.",
        "settings.alerts.explain": "You get a Windows notification when a quota drops "
                                   "below its threshold.  Percent-type (e.g. OpenCode Go): "
                                   "alert when remaining drops below the percent; "
                                   "money-type (e.g. DeepSeek): alert when the balance "
                                   "drops below the amount; state-type (e.g. OpenCode Zen): "
                                   "alert when the balance is insufficient.  Each item can "
                                   "be enabled/disabled individually; thresholds may be "
                                   "negative (e.g. alert when the balance is overdrawn). "
                                   "Items are not re-notified until the quota recovers.",
        "settings.alerts.item": "Item",
        "settings.alerts.enable": "Enable",
        "settings.alerts.threshold": "Threshold",
        "settings.alerts.unit": "Unit",
        "settings.alerts.pct": "% remaining",
        "settings.alerts.money": "amount",
        "settings.alerts.state": "alert on insufficient",
        "settings.alerts.disabled": "Alerts are off (enable them on the General tab)",
        "settings.alerts.no_thresholds": "No configurable alert items.",
        "settings.accounts.explain": "Add, connect or disconnect your AI service "
                                     "accounts here.  Each account's API key is stored "
                                     "only in the local credential store — never shown "
                                     "in the UI or sent anywhere.",
        "settings.accounts.list": "Connected accounts",
        "settings.accounts.credential": "Credential",
        "settings.accounts.set": "Set",
        "settings.accounts.missing": "Missing",
        "settings.accounts.actions": "Actions",
        "settings.accounts.connect": "Connect",
        "settings.accounts.disconnect": "Disconnect",
        "settings.accounts.switch": "Make current",
        "settings.accounts.current": "Current",
        "settings.accounts.add": "Add account…",
        "settings.accounts.add_title": "Add account",
        "settings.accounts.add_provider": "AI service",
        "settings.accounts.add_name": "Account name (optional)",
        "settings.accounts.add_key": "API key / credential",
        "settings.accounts.add_key_placeholder": "Paste API key (leave empty to use environment)",
        "settings.accounts.add_btn": "Add & connect",
        "settings.accounts.duplicate": "This account already exists",
        "settings.accounts.delete_confirm": "Delete account “{name}”? Its quota will no longer be monitored.",
        "settings.accounts.delete_credential": "Also delete the locally stored credential?",
        "settings.accounts.credential_dialog_title": "Credential — {account}",
        "settings.accounts.credential_explain": "The credential is written only to the local "
                                               "credential store (%LOCALAPPDATA%\\AIUsageMonitor\\credentials.env) "
                                               "and used only to authenticate with the service API — "
                                               "never displayed, logged or uploaded.",
        "settings.accounts.credential_saved": "Credential saved",
        "settings.accounts.empty": "No accounts. Click “Add account” to connect your first AI service.",
        "settings.accounts.hint": "Where to get credentials: see “How to use”.",
        "settings.accounts.dashboard": "Dashboard",
        "settings.accounts.show": "Show",
        "settings.accounts.hide": "Hide",
        "settings.accounts.toggle_dashboard": "Toggle on dashboard",
        "settings.accounts.dashboard_hint": "Only “Show” services appear on the main "
                                            "window. “Hide” services are still monitored "
                                            "and alerted — they are just not shown. "
                                            "Disconnected services never appear on the "
                                            "main window.",
        "settings.close": "Close",

        # help window
        "help.title": "How to use — AI Usage Monitor",
    },
}


class Translator:
    """Language-aware string lookup with {format} support."""

    def __init__(self, lang: str = "zh"):
        self.lang = lang if lang in STRINGS else "zh"

    def t(self, key: str, **fmt) -> str:
        table = STRINGS.get(self.lang, STRINGS["zh"])
        text = table.get(key) or STRINGS["zh"].get(key) or key
        if fmt:
            try:
                return text.format(**fmt)
            except (KeyError, IndexError, ValueError):  # pragma: no cover
                return text
        return text


def tr(lang: str, key: str, **fmt) -> str:
    return Translator(lang).t(key, **fmt)
