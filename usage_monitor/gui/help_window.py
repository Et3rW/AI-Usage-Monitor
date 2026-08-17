"""How-to-use window for ordinary users (not developers).

Covers: what the app is, adding each supported service (OpenCode Go,
OpenCode Zen, DeepSeek), where credentials come from and how they are
stored, account switching, alert thresholds, what each number means, tray
behaviour, and troubleshooting ("cannot fetch" is not "balance is 0").
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import fx
from . import theme as th
from .i18n import Translator
from .theme import FONT_BODY, FONT_CARD, FONT_TITLE


def _sections(tr: Translator, info: dict) -> list[tuple[str, str]]:
    """[(heading, body)] in the current language."""
    zh = tr.lang == "zh"

    def _hint(pid: str, zh_text: str) -> str:
        if zh:
            return zh_text
        return info.get(pid, {}).get("credential_hint") or ""

    if zh:
        return [
            ("这是什么?", (
                "AI Usage Monitor 是一个常驻 Windows 托盘的桌面小工具,"
                "统一查看你连接的各 AI 服务的额度/余额。"
                "打开主窗口一眼就能看到:还剩多少、哪个快用完、什么时候恢复。"
                "关闭窗口后它继续在后台运行,把鼠标悬停在托盘图标上即可速览。"
            )),
            ("快速开始", (
                "1. 点击主窗口右上角的“设置”,打开“账户”页;\n"
                "2. 点击“添加账户…”,选择服务,粘贴 API Key,点击“添加并连接”;\n"
                "3. 回到主窗口点击“立即刷新”,就能看到该服务的额度了。\n\n"
                "如果你已经在电脑上配置过环境变量(如 OPENCODE_API_KEY),"
                "程序会自动使用,无需重复填写。"
            )),
            ("添加 OpenCode Go", (
                "OpenCode Go 是订阅制服务,官方只公布各时间窗口的用量百分比"
                "(5 小时 / 每周 / 每月),不公布美元金额。\n\n"
                "凭据获取:" + _hint(
                    'opencode-go',
                    '在 OpenCode 应用的订阅设置中找到 Go API Key,'
                    '在“设置 → 账户”中填写,或设置环境变量'
                    ' OPENCODE_GO_API_KEY / OPENCODE_API_KEY。',
                ) + "\n\n"
                "额度含义:\n"
                "· 5h — 滚动 5 小时窗口,过期即重置;\n"
                "· Weekly — 日历周窗口,周日 00:00 (UTC) 重置;\n"
                "· Monthly — 订阅结算周期窗口,在账单周期纪念日重置。"
            )),
            ("添加 OpenCode Zen", (
                "OpenCode Zen 是按量付费的模型中转服务。官方 API 不公开精确余额,"
                "本程序通过一次最小请求(1 个 token)探测余额状态,每 6 小时最多探测一次:\n"
                "· 正常 — 余额为正;\n"
                "· 余额不足 — 官方返回 CreditsError,请点击详情中的账单链接充值;\n"
                "· 认证失败 — Key 无效或已失效。\n\n"
                "凭据获取:" + _hint(
                    'opencode-zen',
                    '使用你的 OpenCode 中继 Key(通常与 OPENCODE_API_KEY 相同),'
                    '在“设置 → 账户”中填写,或设置环境变量。',
                )
            )),
            ("添加 ChatGPT Codex", (
                "监控你的 ChatGPT Codex / Go 套餐用量与剩余额度:主用量窗口"
                "(Primary,Go 套餐为 30 天滚动窗口)的已用百分比与重置时间;"
                "套餐带付费额度时还会显示 Credits 余额。\n"
                "数据来自 ChatGPT 官方后台接口 GET https://chatgpt.com/backend-api/codex/usage"
                "——与官方 Codex CLI 显示的是同一份数据(已实测验证)。\n\n"
                "凭据获取(三选一,无需全部配置):\n"
                "· 最省事 — 如果你在用官方 Codex 命令行(codex login 登录过),"
                "什么都不用填:程序自动读取 ~/.codex/auth.json,"
                "令牌过期时还会自动刷新;\n"
                "· 粘贴会话 Cookie — 登录 chatgpt.com 后,从浏览器开发者工具复制"
                " __Secure-next-auth.session-token 的值,在“设置 → 账户”中填写;\n"
                "· 环境变量 — 设置 CODEX_ACCESS_TOKEN(access token)或"
                " CODEX_SESSION_TOKEN(会话 Cookie)。\n\n"
                "额度含义:\n"
                "· Primary — 主用量窗口(Go 套餐为 30 天滚动),百分比为已用比例,"
                "重置时间即额度恢复时刻;\n"
                "· Secondary — 套餐提供的第二窗口(如有);\n"
                "· Credits — 付费额度余额(美元,如套餐包含)。"
            )),
            ("添加 DeepSeek / OpenRouter / Moonshot(以及其他 AI 服务)", (
                "DeepSeek 使用官方余额接口:GET https://api.deepseek.com/user/balance,"
                "显示人民币余额。\n"
                "OpenRouter 使用官方额度接口:GET https://openrouter.ai/api/v1/auth/key,"
                "显示当月剩余额度百分比。\n"
                "Moonshot (Kimi) 使用官方余额接口:"
                "GET https://api.moonshot.cn/v1/users/me/balance,显示人民币余额。\n\n"
                "凭据获取:" + _hint(
                    'deepseek',
                    'DeepSeek: 在 https://platform.deepseek.com → API Keys 创建,'
                    '设置环境变量 DEEPSEEK_API_KEY;\n'
                    'OpenRouter: 在 https://openrouter.ai/settings/keys 创建,'
                    '设置环境变量 OPENROUTER_API_KEY;\n'
                    'Moonshot: 在 https://platform.moonshot.cn/console/api-keys 创建,'
                    '设置环境变量 MOONSHOT_API_KEY。',
                ) + "\n\n"
                "程序采用 Provider/Account 架构,后续支持的 AI 服务会出现在"
                "“设置 → 账户 → 添加账户”的服务列表中,操作方式完全相同。"
            )),
            ("凭据与安全", (
                "· API Key 只保存在本机凭据库 %LOCALAPPDATA%\\AIUsageMonitor\\credentials.env"
                "(仅当前用户可读),只用于向对应服务的官方 API 鉴权;\n"
                "· 凭据不会显示在主界面,不会写入日志、错误报告或截图,也不会发送给任何第三方;\n"
                "· 设置页可随时修改或删除凭据;删除账户时可一并删除本机保存的凭据;\n"
                "· 你也可以不用本程序存储凭据,改用环境变量,程序会自动读取。"
            )),
            ("管理多个账户", (
                "在“设置 → 账户”中:\n"
                "· 添加账户 — 同一服务可添加多个账户(如工作/个人),各账户数据完全独立;\n"
                "· 连接 / 断开 — 控制是否监控该账户;\n"
                "· 设为当前 — 标记该账户为当前账户;\n"
                "· 切换主面板显示 — 控制该服务是否出现在主窗口。隐藏的服务仍会监控与预警,"
                "只是不在主窗口展示;未连接(未设置账户)的服务不会出现在主窗口;\n"
                "· 删除 — 停止监控并(可选)删除本机凭据。\n"
                "主窗口汇总卡片上带账户下拉框,可随时切换当前账户。"
            )),
            ("设置额度预警", (
                "“设置 → 额度预警”可对每个服务/额度项单独设置阈值:\n"
                "· 百分比型(OpenCode Go / OpenRouter): 剩余额度低于该百分比时提醒,如 20%;\n"
                "· 金额型(DeepSeek / Moonshot): 余额低于该金额时提醒,如 ¥10;\n"
                "· 状态型(OpenCode Zen): 余额不足时提醒。\n\n"
                "每一项都有单独的启用开关,可只关掉某一条预警;"
                "阈值允许填写负数(例如余额透支超过 ¥5 时提醒)。"
                "提醒通过 Windows 通知弹出。同一项在额度恢复前不会反复提醒"
                "(最短间隔可在“通用”页调整),不会打扰你。"
            )),
            ("托盘与后台运行", (
                "· 鼠标悬停托盘图标 — 弹出额度速览面板(深浅色随主题),移开鼠标自动收起;\n"
                "· 左键双击托盘图标 — 打开/隐藏主窗口;\n"
                "· 右键单击托盘图标 — 状态菜单(含实时额度、设置、使用说明、退出);\n"
                "· 关闭主窗口 — 默认最小化到托盘继续后台运行(可在设置中关闭此行为);\n"
                "· 勾选“开机自动启动”后,开机即在后台运行。\n"
                "真正退出请使用托盘菜单的“退出”。"
            )),
            ("常见问题", (
                "· “无法获取” ≠ 额度为 0 — 这是网络/认证/服务端问题,程序不会把获取失败显示成 0;\n"
                "· “认证失败” — Key 错误或已失效,检查“设置 → 账户”中的凭据;\n"
                "· 数据不更新 — 检查网络;自动刷新间隔默认 300 秒,可手动“立即刷新”;\n"
                "· 日志位置 — %LOCALAPPDATA%\\AIUsageMonitor\\aum.log(不含任何凭据)。"
            )),
        ]
    return [
        ("What is this?", (
            "AI Usage Monitor is a small Windows tray app that shows the "
            "quota/balance of every AI service you connect.  The main window "
            "answers at a glance: what is connected, how much is left, what "
            "is running low, and when it resets.  Closing the window keeps "
            "the app running in the background; hover the tray icon for a "
            "quick glance."
        )),
        ("Quick start", (
            "1. Open Settings (top-right of the main window) → Accounts;\n"
            "2. Click “Add account…”, pick the service, paste the API key, "
            "click “Add & connect”;\n"
            "3. Back in the main window click “Refresh” — the quota appears.\n\n"
            "If you already have the credential in an environment variable "
            "(e.g. OPENCODE_API_KEY), the app uses it automatically."
        )),
        ("Adding OpenCode Go", (
            "OpenCode Go is a subscription.  The official API only exposes "
            "usage percentages per window (5-hour / weekly / monthly) — it "
            "never exposes dollar amounts.\n\n"
            f"Credential: {_hint('opencode-go', '')}\n\n"
            "What the numbers mean:\n"
            "· 5h — rolling 5-hour window, resets when the window ends;\n"
            "· Weekly — calendar week, resets Sunday 00:00 UTC;\n"
            "· Monthly — subscription billing cycle, resets on the cycle "
            "anniversary."
        )),
        ("Adding OpenCode Zen", (
            "OpenCode Zen is a pay-as-you-go model relay.  The official API "
            "does not expose the exact balance, so this app probes the "
            "balance state with one minimal request (1 token), at most once "
            "every 6 hours:\n"
            "· OK — balance is positive;\n"
            "· Insufficient — official CreditsError; use the billing link in "
            "the details to top up;\n"
            "· Auth failed — the key is invalid or expired.\n\n"
            f"Credential: {_hint('opencode-zen', '')}"
        )),
        ("Adding ChatGPT Codex", (
            "Monitors your ChatGPT Codex / Go plan usage and remaining "
            "quota: the main usage window (Primary — a 30-day rolling "
            "window on the Go plan) with its consumed percent and reset "
            "time; paid Credits (USD) are shown when the plan has them.\n"
            "Data comes from the official ChatGPT backend "
            "(GET https://chatgpt.com/backend-api/codex/usage) — the same "
            "data the official Codex CLI shows (verified).\n\n"
            "Credentials (any one of these; you do not need all):\n"
            "· Easiest — if you use the official Codex CLI (you ran "
            "`codex login`), nothing to fill in: the app reads "
            "~/.codex/auth.json automatically and refreshes the token "
            "when it expires;\n"
            "· Session cookie — log in at chatgpt.com, copy the value of the "
            "__Secure-next-auth.session-token cookie from the browser "
            "developer tools, and paste it in Settings → Accounts;\n"
            "· Environment — set CODEX_ACCESS_TOKEN (an access token) or "
            "CODEX_SESSION_TOKEN (the session cookie).\n\n"
            "What the numbers mean:\n"
            "· Primary — the main usage window (30-day rolling on Go); the "
            "percent is how much has been consumed, the reset time is when "
            "quota is restored;\n"
            "· Secondary — a second window when the plan exposes one;\n"
            "· Credits — paid credit balance in USD (when the plan has one)."
        )),
        ("Adding DeepSeek / OpenRouter / Moonshot (and other AI services)", (
            "DeepSeek uses the official balance endpoint "
            "(GET https://api.deepseek.com/user/balance) and shows your CNY "
            "balance.\n"
            "OpenRouter uses the official quota endpoint "
            "(GET https://openrouter.ai/api/v1/auth/key) and shows the "
            "remaining monthly credit percent.\n"
            "Moonshot (Kimi) uses the official balance endpoint "
            "(GET https://api.moonshot.cn/v1/users/me/balance) and shows "
            "your CNY balance.\n\n"
            f"Credentials: {_hint('deepseek', '')}\n\n"
            "The app is built on a Provider/Account architecture: new AI "
            "services appear in Settings → Accounts → Add account with the "
            "exact same workflow."
        )),
        ("Credentials & security", (
            "· API keys are stored only in the local credential store "
            "%LOCALAPPDATA%\\AIUsageMonitor\\credentials.env (readable by "
            "your user only) and used only to authenticate with the "
            "corresponding official API;\n"
            "· Credentials are never shown on the main window, never written "
            "to logs, error reports, screenshots or snapshots, and never "
            "sent to third parties;\n"
            "· You can edit or delete them anytime in Settings; deleting an "
            "account can also delete its stored credential;\n"
            "· Alternatively use environment variables — the app reads them "
            "automatically."
        )),
        ("Managing multiple accounts", (
            "In Settings → Accounts:\n"
            "· Add account — multiple accounts per service (e.g. work/personal), "
            "each fully independent;\n"
            "· Connect / Disconnect — whether the account is monitored;\n"
            "· Make current — mark the account as the current one;\n"
            "· Toggle on dashboard — show/hide this service on the main window. "
            "Hidden services are still monitored and alerted, just not shown; "
            "disconnected services (no account set up) never appear on the "
            "main window;\n"
            "· Delete — stop monitoring and (optionally) remove the stored key.\n"
            "The overview cards carry an account dropdown to switch the "
            "current account at any time."
        )),
        ("Quota alerts", (
            "Settings → Alerts lets you set a threshold per service/quota item:\n"
            "· Percent-type (OpenCode Go / OpenRouter): alert when the remaining "
            "quota drops below the percent, e.g. 20%;\n"
            "· Money-type (DeepSeek / Moonshot): alert when the balance drops "
            "below the amount, e.g. ¥10;\n"
            "· State-type (OpenCode Zen): alert when the balance is insufficient.\n\n"
            "Every item has its own enable switch, so you can turn off a single "
            "alert; thresholds may be negative (e.g. alert when the balance "
            "goes below -¥5, i.e. overdrawn).  Alerts arrive as Windows "
            "notifications.  The same item is not re-notified until the quota "
            "recovers (min. interval configurable on the General tab) — no "
            "nagging."
        )),
        ("Tray & background", (
            "· Hover the tray icon — quick-glance panel (light/dark follows the theme) with quota "
            "percentages; it hides when the mouse moves away;\n"
            "· Double-click the tray icon — open/hide the main window;\n"
            "· Right-click the tray icon — live status menu (settings, how-to, quit);\n"
            "· Closing the main window — minimizes to the tray and keeps "
            "running (configurable);\n"
            "· “Start automatically with Windows” launches it in the "
            "background at login.\n"
            "To fully quit, use “Quit” in the tray menu."
        )),
        ("Troubleshooting", (
            "· “Unavailable” does NOT mean the quota is 0 — it is a network/"
            "auth/server issue; the app never shows a fetch failure as zero;\n"
            "· “Auth failed” — wrong or expired key; check the credential in "
            "Settings → Accounts;\n"
            "· Stale data — check your network; the default auto-refresh "
            "interval is 300 s, or hit “Refresh”;\n"
            "· Logs — %LOCALAPPDATA%\\AIUsageMonitor\\aum.log (contains no "
            "credentials)."
        )),
    ]


class HelpWindow:
    def __init__(self, root: tk.Tk, tr: Translator, controller):
        self._root = root
        self._tr = tr
        self._controller = controller
        self._window: tk.Toplevel | None = None

    def close(self) -> None:
        """Destroy the window (used when the theme flips so the next show()
        rebuilds it with the new palette)."""
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:  # pragma: no cover - already gone
                pass
            self._window = None

    def show(self) -> None:
        if self._window is not None and self._window.winfo_exists():
            self._window.deiconify()
            self._window.lift()
            return
        tr = self._tr
        win = tk.Toplevel(self._root)
        win.title(tr.t("help.title"))
        win.geometry("760x640")
        win.minsize(560, 420)
        win.transient(self._root)
        win.configure(bg=th.C_BG)
        fx.round_corners(win)
        fx.dark_title_bar(win, dark=th.current.dark)
        self._window = win

        text = tk.Text(win, wrap="word", padx=18, pady=12,
                       font=FONT_BODY, relief="flat", bg=th.C_CARD,
                       fg=th.C_TEXT, highlightthickness=1,
                       highlightbackground=th.C_BORDER, highlightcolor=th.C_BORDER)
        scroll = ttk.Scrollbar(win, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        text.pack(fill="both", expand=True)
        self._text = text

        info = self._controller.registered_providers
        text.insert("end", tr.t("help.title") + "\n\n", ("h1",))
        for heading, body in _sections(tr, info):
            text.insert("end", heading + "\n", ("h2",))
            text.insert("end", body + "\n\n", ("body",))
        text.configure(state="disabled")
        text.tag_configure("h1", font=("Segoe UI", 15, "bold"),
                           foreground=th.C_ACCENT)
        text.tag_configure("h2", font=("Segoe UI", 12, "bold"),
                           foreground=th.C_TEXT, spacing1=10, spacing3=4)
        # body slightly softer than pure white for comfortable long-form
        # reading while staying well above accessibility contrast
        text.tag_configure("body", spacing1=2, spacing3=2,
                           foreground=th.C_SOFT_TEXT)
