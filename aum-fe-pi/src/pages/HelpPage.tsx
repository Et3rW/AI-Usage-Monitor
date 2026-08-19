import { useT, useLocale } from '../i18n'
import { useState } from 'react'
import styles from './HelpPage.module.css'

type Section = [string, string]

/**
 * One-time capture script for the OpenAI platform session key.
 *
 * OpenAI's balance endpoint accepts only the platform *session* key
 * (sess-…), which exists in the Authorization header of the network
 * requests the logged-in dashboard makes.  This script hooks fetch on the
 * platform page, waits for the next request, copies the sess- token to the
 * clipboard, then removes itself.
 *
 * Usage: log in at platform.openai.com → F12 → Console → paste → Enter →
 * reload the page (or trigger any request).  The token lands on the
 * clipboard; paste it into the app's OpenAI credential field.
 */
const SESSION_CAPTURE_SCRIPT = `(function () {
  var patched = false;
  if (window.__aumSessHook) { console.log('抓取脚本已在运行，刷新页面即可'); return; }
  window.__aumSessHook = true;
  var origFetch = window.fetch.bind(window);
  window.fetch = function () {
    var args = arguments;
    var p = origFetch.apply(window, args);
    try {
      var req = args[0], init = args[1] || {};
      var headers = init.headers || (req && req.headers) || {};
      var auth = headers.Authorization || headers.authorization || '';
      if (!auth && typeof headers.get === 'function') { try { auth = headers.get('Authorization') || ''; } catch (e) {} }
      var m = /^Bearer\\s+(sess-[A-Za-z0-9_\\-]+)/.exec(auth);
      if (m) {
        var token = m[1];
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(token).then(
            function () { console.log('[AUM] ✓ 已复制 sess 会话密钥到剪贴板'); },
            function () { console.log('[AUM] 复制失败，请手动复制: ' + token); }
          );
        } else {
          console.log('[AUM] 会话密钥: ' + token);
        }
        window.fetch = origFetch;
        window.__aumSessHook = false;
      }
    } catch (e) {}
    return p;
  };
  console.log('[AUM] 抓取脚本已就绪 — 现在刷新本页面（或点击页面上任意操作触发请求）');
  if (patched) return;
  patched = true;
})();`

export function HelpPage() {
  const t = useT()
  const locale = useLocale()
  const [copied, setCopied] = useState(false)

  const copyScript = async () => {
    try {
      await navigator.clipboard.writeText(SESSION_CAPTURE_SCRIPT)
      setCopied(true)
      setTimeout(() => setCopied(false), 4000)
    } catch {
      // fallback for restricted clipboard contexts
      const ta = document.createElement('textarea')
      ta.value = SESSION_CAPTURE_SCRIPT
      document.body.appendChild(ta)
      ta.select()
      try {
        document.execCommand('copy')
        setCopied(true)
        setTimeout(() => setCopied(false), 4000)
      } catch {
        /* no-op */
      }
      ta.remove()
    }
  }

  const sections = locale === 'en' ? EN : ZH
  return (
    <div className="page">
      <div className="pageHeader">
        <h1 className="pageTitle">{t('nav.help')}</h1>
      </div>
      {sections.map(([heading, body], i) => (
        <section key={i} className={styles.card}>
          <h2 className={styles.title}>{heading}</h2>
          <p className={styles.body}>{body}</p>
          {heading === ZH[5][0] || heading === EN[5][0] ? (
            <div className={styles.scriptBlock}>
              <p className={styles.scriptHint}>
                {locale === 'en'
                  ? 'Copy the capture script, run it in the DevTools console of the already-open platform.openai.com page, reload the page — the session key lands on your clipboard automatically.'
                  : '复制下面的抓取脚本，到已打开的 platform.openai.com 页面按 F12 → Console 粘贴并回车，然后刷新页面 — 会话密钥会自动复制到剪贴板。'}
              </p>
              <button
                className="btn btn-primary"
                onClick={() => void copyScript()}
                style={{ padding: '6px 14px' }}
              >
                {copied
                  ? (locale === 'en' ? '✓ Copied — paste it into the page console' : '✓ 已复制 — 粘贴到页面控制台执行')
                  : (locale === 'en' ? 'Copy session capture script' : '复制会话抓取脚本')}
              </button>
              <pre className={styles.scriptPreview}>
                {SESSION_CAPTURE_SCRIPT.slice(0, 140)}…
              </pre>
            </div>
          ) : null}
        </section>
      ))}
    </div>
  )
}

const ZH: Section[] = [
  ['这是什么?', 'AI Usage Monitor 是一个常驻 Windows 托盘的桌面小工具,统一查看你连接的各 AI 服务的额度/余额。打开主窗口一眼就能看到:还剩多少、哪个快用完、什么时候恢复。关闭窗口后它继续在后台运行;托盘图标悬停可见速览,右键可操作。'],
  ['快速开始', '1. 左侧导航进入「设置」,打开「账户」;\n2. 在「添加账户」中选择服务,填写账户标识,粘贴 API Key,点击「添加」;\n3. 回到总览页点击「刷新」,就能看到该服务的额度了。\n\n如果你已经在电脑上配置过环境变量(如 OPENCODE_API_KEY),程序会自动使用,无需重复填写。'],
  ['添加 OpenCode Go', 'OpenCode Go 是订阅制服务,官方只公布各时间窗口的用量百分比(5 小时 / 每周 / 每月),不公布美元金额。\n\n凭据获取:在 OpenCode 应用的订阅设置中找到 Go API Key,在「设置 → 账户」中填写,或设置环境变量 OPENCODE_GO_API_KEY / OPENCODE_API_KEY。\n\n额度含义:\n· 5h — 滚动 5 小时窗口,过期即重置;\n· Weekly — 日历周窗口,周日 00:00 (UTC) 重置;\n· Monthly — 订阅结算周期窗口,在账单周期纪念日重置。'],
  ['添加 OpenCode Zen', 'OpenCode Zen 是按量付费的模型中转服务。官方 API 不公开精确余额,本程序通过一次最小请求(1 个 token)探测余额状态,每 6 小时最多探测一次:\n· 正常 — 余额为正;\n· 余额不足 — 官方返回 CreditsError,请点击账单链接充值;\n· 认证失败 — Key 无效或已失效。\n\n凭据获取:使用你的 OpenCode 中继 Key(通常与 OPENCODE_API_KEY 相同),在「设置 → 账户」中填写,或设置环境变量。'],
  ['添加 ChatGPT Codex', '监控你的 ChatGPT Codex / Go 套餐用量与剩余额度:主用量窗口(Primary,Go 套餐为 30 天滚动窗口)的已用百分比与重置时间;套餐带付费额度时还会显示 Credits 余额。\n数据来自 ChatGPT 官方后台接口(与官方 Codex CLI 同源,已实测)。\n\n凭据获取(三选一,无需全部配置):\n· 最省事 — 如果你在用官方 Codex 命令行(codex login 登录过),账户 ID 与名称随意填即可:程序自动读取 ~/.codex/auth.json,令牌过期时还会自动刷新;\n· 粘贴会话 Cookie — 登录 chatgpt.com 后,从浏览器开发者工具复制 __Secure-next-auth.session-token 的值,在「设置 → 账户」中填写;\n· 环境变量 — 设置 CODEX_ACCESS_TOKEN 或 CODEX_SESSION_TOKEN。\n\n额度含义:\n· Primary — 主用量窗口(Go 套餐为 30 天滚动),百分比为已用比例;\n· Secondary — 套餐提供的第二窗口(如有);\n· Credits — 付费额度余额(美元,如套餐包含)。'],
  ['添加 OpenAI', 'OpenAI 平台**没有**用 API Key 查询余额的官方接口(dashboard 余额端点只接受浏览器会话密钥)。本程序通过平台会话密钥(sess-…)查询剩余余额(美元)。\n\n如何获取会话密钥(一次性,会话过期后需重新抓取):\n1. 用浏览器登录 https://platform.openai.com/account/usage 并保持登录;\n2. 点击下方按钮复制「会话抓取脚本」;\n3. 在已打开的页面按 F12 → Console(控制台),粘贴脚本并回车;\n4. 刷新页面(或点击页面上任意操作)触发一次网络请求;\n5. 脚本会把 sess- 会话密钥自动复制到剪贴板(控制台会有 ✓ 提示);\n6. 回到本程序,在「设置 → 新增账户」选 OpenAI,把密钥粘贴到 API Key 栏,点击「新增」。\n\n安全说明:会话密钥只保存在本机凭据库,只发送到 api.openai.com;它等同于账号登录态,请勿泄露给第三方。'],
  ['添加 DeepSeek / OpenRouter / Moonshot', 'DeepSeek 使用官方余额接口,显示人民币余额;OpenRouter 使用官方额度接口,显示当月剩余额度百分比;Moonshot (Kimi) 使用官方余额接口,显示人民币余额。\n\n凭据获取:\n· DeepSeek: https://platform.deepseek.com → API Keys,设置环境变量 DEEPSEEK_API_KEY;\n· OpenRouter: https://openrouter.ai/settings/keys 创建,设置环境变量 OPENROUTER_API_KEY;\n· Moonshot: https://platform.moonshot.cn/console/api-keys 创建,设置环境变量 MOONSHOT_API_KEY。\n\n也可以都在「设置 → 账户」中直接填写,效果相同。'],
  ['凭据与安全', '· API Key 只保存在本机凭据库 %LOCALAPPDATA%\\AIUsageMonitor\\credentials.env(仅当前用户可读),只用于向对应服务的官方 API 鉴权;\n· 凭据不会显示在界面,不会写入日志、错误报告或截图,也不会发送给任何第三方;\n· 设置页的账户管理可随时设置或清除凭据;删除账户不影响已存凭据(可另行清除);\n· 你也可以不用本程序存储凭据,改用环境变量,程序会自动读取。'],
  ['管理多个账户', '同一服务可添加多个账户(如工作/个人),各账户数据完全独立。设置页提供:添加账户、命名、启用/停用、设置/清除凭据、删除。'],
  ['设置额度预警', '「预警」页展示当前预警与历史;「设置 → 预警」可对每个服务/额度项单独设置阈值:\n· 百分比型(OpenCode Go / OpenRouter): 剩余额度低于该百分比时提醒;\n· 金额型(DeepSeek / Moonshot / OpenAI): 余额低于该金额时提醒;\n· 状态型(OpenCode Zen): 余额不足时提醒。\n\n每一项都有独立的启用开关;阈值允许填负数;提醒通过 Windows 通知弹出。同一项在额度恢复前不会反复提醒。'],
  ['托盘与后台运行', '· 托盘图标悬停 — 显示额度摘要;\n· 左键单击托盘图标 — 弹速览小窗(再点收起);\n· 左键双击托盘图标 — 打开/隐藏主窗口;\n· 右键单击托盘图标 — 实时状态菜单:打开窗口 / 刷新 / 设置 / 使用说明 / 退出;\n· 关闭主窗口 — 默认最小化到托盘继续后台运行(可在「设置 → 桌面行为」关闭);\n· 勾选「开机启动」后,开机即在后台运行。\n真正退出请使用托盘菜单的「退出」。'],
  ['常见问题', '· 「无法获取」≠ 额度为 0 — 这是网络/认证/服务端问题,程序不会把获取失败显示成 0;\n· 「认证失败」 — Key 错误或已失效,检查「设置 → 账户」中的凭据;\n· 数据不更新 — 检查网络;自动刷新间隔默认 300 秒,可手动「刷新」;\n· 日志位置 — %LOCALAPPDATA%\\AIUsageMonitor\\desktop.log(不含任何凭据)。'],
]

const EN: Section[] = [
  ['What is this?', 'AI Usage Monitor is a small Windows tray app that shows the quota/balance of every AI service you connect. The main window answers at a glance: what is connected, how much is left, what is running low, and when it resets. Closing the window keeps the app running in the background; hover or click the tray icon for a quick glance, right-click for actions.'],
  ['Quick start', '1. Go to Settings (left sidebar) → Accounts;\n2. In "Add account", pick the service, enter an account id, paste the API key, click Add;\n3. Back on Overview, click Refresh — the quota appears.\n\nIf you already have the credential in an environment variable (e.g. OPENCODE_API_KEY), the app uses it automatically.'],
  ['Adding OpenCode Go', 'OpenCode Go is a subscription. The official API only exposes usage percentages per window (5-hour / weekly / monthly) — it never exposes dollar amounts.\n\nCredential: find the Go API key in your OpenCode subscription settings and paste it under Settings → Accounts, or set OPENCODE_GO_API_KEY / OPENCODE_API_KEY.\n\nWhat the numbers mean:\n· 5h — rolling 5-hour window, resets when the window ends;\n· Weekly — calendar week, resets Sunday 00:00 UTC;\n· Monthly — subscription billing cycle, resets on the cycle anniversary.'],
  ['Adding OpenCode Zen', 'OpenCode Zen is a pay-as-you-go model relay. The official API does not expose the exact balance, so this app probes the balance state with one minimal request (1 token), at most once every 6 hours:\n· OK — balance is positive;\n· Insufficient — official CreditsError; top up via the billing link;\n· Auth failed — the key is invalid or expired.\n\nCredential: your OpenCode relay key (usually the same as OPENCODE_API_KEY) under Settings → Accounts, or an environment variable.'],
  ['Adding ChatGPT Codex', 'Monitors your ChatGPT Codex / Go plan usage and remaining quota: the main usage window (Primary — a 30-day rolling window on Go) plus paid Credits (USD) when the plan has them. Data comes from the official ChatGPT backend — the same data the official Codex CLI shows (verified).\n\nCredentials (any one of these):\n· Easiest — if you use the official Codex CLI (you ran `codex login`), any account id/name works; the app reads ~/.codex/auth.json automatically and refreshes the token when it expires;\n· Session cookie — log in at chatgpt.com, copy the value of the __Secure-next-auth.session-token cookie and paste it under Settings → Accounts;\n· Environment — set CODEX_ACCESS_TOKEN or CODEX_SESSION_TOKEN.\n\nWhat the numbers mean:\n· Primary — the main usage window (30-day rolling on Go); the percent is how much has been consumed;\n· Secondary — a second window when the plan exposes one;\n· Credits — paid credit balance in USD (when the plan has one).'],
  ['Adding OpenAI', 'The OpenAI platform has **no official API-key endpoint** to query the account balance — the dashboard balance API only accepts the browser session key. This app queries the remaining balance (USD) with that platform session key (sess-…).\n\nHow to get the session key (one-time; re-capture when the session expires):\n1. Log in and stay on https://platform.openai.com/account/usage in a browser;\n2. Click the button below to copy the capture script;\n3. On the already-open page press F12 → Console, paste the script and press Enter;\n4. Reload the page (or trigger any request);\n5. The script copies the sess- session key to your clipboard automatically (a ✓ appears in the console);\n6. Back in this app, go to Settings → Add account, pick OpenAI, paste the key into the API Key field and click Add.\n\nSecurity: the session key is stored only in the local credential store and sent only to api.openai.com; it is equivalent to an account login, so never share it.'],
  ['Adding DeepSeek / OpenRouter / Moonshot', 'DeepSeek uses the official balance endpoint and shows your CNY balance. OpenRouter uses the official quota endpoint and shows the remaining monthly credit percent. Moonshot (Kimi) uses the official balance endpoint and shows your CNY balance.\n\nCredentials:\n· DeepSeek: create at https://platform.deepseek.com → API Keys, or set DEEPSEEK_API_KEY;\n· OpenRouter: create at https://openrouter.ai/settings/keys, or set OPENROUTER_API_KEY;\n· Moonshot: create at https://platform.moonshot.cn/console/api-keys, or set MOONSHOT_API_KEY.\n\nYou can also paste them directly under Settings → Accounts.'],
  ['Credentials & security', '· API keys are stored only in the local credential store %LOCALAPPDATA%\\AIUsageMonitor\\credentials.env (readable by your user only) and used only to authenticate with the corresponding official API;\n· Credentials are never shown in the UI, never written to logs, error reports or screenshots, and never sent to third parties;\n· The settings page lets you set or clear a credential at any time; deleting an account does not erase the stored credential (clear it separately);\n· You can also skip the built-in store entirely and use environment variables.'],
  ['Managing multiple accounts', 'You can add several accounts for the same service (work / personal…); each account\'s data is fully independent. The settings page provides: add account, rename, enable/disable, set/clear credential, delete.'],
  ['Quota alerts', 'The Alerts page shows active alerts and history; Settings → Alerts configures a threshold per service/resource:\n· percent resources (OpenCode Go / OpenRouter): alert when remaining is below the percent;\n· money resources (DeepSeek / Moonshot / OpenAI): alert when the balance is below the amount;\n· state resources (OpenCode Zen): alert when the balance is insufficient.\n\nEvery item has its own on/off switch; negative thresholds are allowed; alerts pop up as Windows notifications and never repeat before the quota recovers.'],
  ['Tray & background', '· Hover the tray icon — see the quota summary;\n· Left-click the tray icon — quick-view panel (click again to close);\n· Double-click the tray icon — open/hide the main window;\n· Right-click the tray icon — live status menu: Open / Refresh / Settings / How to use / Quit;\n· Closing the window — minimizes to the tray by default (configurable under Settings → Desktop behavior);\n· "Start on boot" launches the app in the background at logon.\nUse the tray menu\'s Quit to actually exit.'],
  ['FAQ', '· "Cannot fetch" ≠ quota is 0 — it is a network/auth/server issue; the app never shows a failed fetch as 0;\n· "Auth failed" — the key is wrong or expired; check the credential under Settings → Accounts;\n· Data not updating — check the network; the auto-refresh interval defaults to 300 s and you can hit Refresh manually;\n· Logs — %LOCALAPPDATA%\\AIUsageMonitor\\desktop.log (no credentials).'],
]
