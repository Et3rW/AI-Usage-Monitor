# AI Usage Monitor

统一的 AI 服务额度/余额监控桌面应用(Windows):常驻系统托盘,一键速览
OpenCode Go / OpenCode Zen / ChatGPT Codex / DeepSeek 等 AI 服务的剩余额度;
额度低于阈值时通过 Windows 通知提醒。面向普通用户,无需理解技术细节。

- 默认界面为全新 Web 版桌面看板(React 前端 + FastAPI 后端,Edge WebView2
  原生窗口呈现;不再使用 Tkinter 界面,但 Tk 旧界面与 CLI 仍保留可用)
- 双击 EXE 直接运行;凭据只在本机凭据库,绝不显示、记录或上传
- GUI 与后端解耦:视图只通过 JSON-safe snapshot 渲染(测试强制)
- Provider/Account 架构:多服务、多账户、数据彼此独立
- 可靠性:timeout / retry(指数退避+jitter,与官方 CLI 参数一致)/ rate
  limiting / TTL cache / graceful failure;单个账户失败绝不影响其他账户

> **版本说明**:本仓库是 AI Usage Monitor 桌面应用的最新版 — React Web
> 界面(前端源码见 `aum-fe-pi/`,构建产物见 `web/`)+ Python 后端
> (`usage_monitor/` + `api/`)。功能覆盖:系统托盘、后台常驻、使用说明、
> 引导与账户/凭据管理、额度预警、深浅主题、多账户等。

## 新增页面与功能

| 页面/功能 | 路径 | 说明 |
|---|---|---|
| 总览 / 服务 / 统计 / 预警 / 设置 | `/`、`/services`、`/statistics`、`/alerts`、`/settings` | 主界面五大页面 |
| 使用说明 | 侧边栏「使用说明」→ `/help` | 完整使用指南,中英双语 |
| 账户与凭据 | `/setup.html` | 引导 + 更多模型 + 凭据录入:添加任意服务账户并直接保存 API Key / Cookie;设置/清除凭据、设为当前、重命名、启用/停用、删除 |
| 系统托盘 | — | 悬停摘要;单击开合速览小窗;双击开合主窗口;右键实时状态菜单(打开/刷新/设置/使用说明/账户与凭据/退出);预警通知 |
| 后台常驻 | — | 关闭窗口默认最小化到托盘继续运行(设置中可关) |
| 开机自启 | — | 写 HKCU Run 注册表项 |

新增 API(供上述页面使用,凭据只进本地凭据库、绝不回传):
`POST /api/accounts`、`GET /api/accounts/credentials`、
`PUT|DELETE /api/accounts/{provider}/{account_id}/credential`、
`PUT /api/accounts/{provider}/{account_id}/active`。

## 功能 / Features

| 功能 | 说明 |
|---|---|
| 现代界面 | 「极光之夜」(Aurora Night)整体暗色设计:深空海军蓝页面 + 深色抬升卡片 + 青碧→紫罗兰极光强调色;沉浸式暗色标题栏(DWM);主窗口顶部新增「整体状态」英雄条(最低剩余百分比 + 全部正常/预警/错误 + 服务健康计数);Win11 圆角;卡片悬停高亮并随健康状态着色边框;托盘/窗口/EXE 统一的新极光仪表盘图标;设置/帮助/详情窗与主界面同一套视觉语言 |
| 深浅色主题 | 设置 → 通用 →「主题外观」:深色(Aurora Night)/ 浅色(Aurora Day,整套浅色主题:浅灰页面 + 白色卡片 + 深色文字)/ 跟随系统(自动跟随 Windows 深浅色偏好,系统切换时应用即时切换);主窗口、设置、帮助、详情、托盘速览面板全部同步换肤;标题栏深浅也随之切换 |
| 系统托盘 | 鼠标悬停托盘图标:与主界面同风格的额度速览面板(极光表头 + 状态圆点 + 百分比 + 「打开主窗口/刷新」快捷操作,淡入动画;面板随深浅色主题自动换肤);左键双击:打开/隐藏主窗口;右键:实时状态菜单 + 设置/说明/退出 |
| 等比缩放 | 主窗口放大/最大化时,卡片及内部内容(字体、进度条、间距)随窗口等比例缩放;卡片内文字紧凑排列、顶部对齐,不会因窗口变大而拉出稀疏的行间距 |
| 后台常驻 | 关闭主窗口默认最小化到托盘继续运行(可配置);托盘菜单「退出」才真正退出 |
| 多账户 | 同一服务可添加多个账户(工作/个人…),各自独立;连接/断开/切换/删除 |
| 更多模型入口 | 引导面板「更多模型…」一键直达添加账户对话框,DeepSeek / OpenRouter / Moonshot 等全部服务即点即加 |
| 额度预警 | 按服务·额度项设置阈值(百分比/金额/状态),每项可单独启用/停用,阈值可为负数;Windows 通知提醒;恢复前不重复提醒 |
| 中 / English | 设置中即时切换,立即生效 |
| 开机自启 | HKCU Run 注册表项(无需管理员),启动即后台运行 |
| 使用说明 | 主界面「使用说明」入口,面向普通用户的完整指南 |

## 支持的 AI 服务

| 服务 | 数据来源 | 展示内容 |
|---|---|---|
| OpenCode Go | 官方 `GET https://opencode.ai/zen/go/v1/usage` | 5h / Weekly / Monthly 用量百分比 + 重置时间 |
| OpenCode Zen | 官方 relay 余额探测(最小请求,默认 6h 一次) | 余额状态:正常 / 不足 / 认证失败 |
| ChatGPT Codex | 官方 `GET https://chatgpt.com/backend-api/codex/usage`(与官方 Codex CLI 同源,已实测) | Primary / Secondary 用量百分比 + 重置时间;有付费额度时显示 Credits(USD) |
| DeepSeek | 官方 `GET https://api.deepseek.com/user/balance` | 人民币余额(CNY) |
| OpenRouter | 官方 `GET https://openrouter.ai/api/v1/auth/key` | 当月 Credits 剩余百分比 |
| Moonshot (Kimi) | 官方 `GET https://api.moonshot.cn/v1/users/me/balance` | 人民币余额(CNY) |

新增服务 = 在 `usage_monitor/providers/` 加一个模块 + 注册一行,界面自动适配。

## 运行 / Run

```bash
# 源码运行(默认 Web 桌面壳:起服务 + 开 WebView2 窗口 + 系统托盘)
python launcher.py
# 或仅启动后端 API(headless):python -m api
# 旧 Tkinter 界面仍可用:python -m usage_monitor.gui

# 打包后的 EXE:双击 dist\AIUsageMonitor.exe
```

首次使用:左键托盘图标或直接打开后的窗口 →「账户与凭据」(`/setup.html`)
→ 选择服务、填写账户标识并粘贴 API Key,「添加并保存凭据」;或走
「设置 → 账户」添加后再到「账户与凭据」补填凭据(Codex 会话 Cookie 同理);
也可以只设置环境变量(`OPENCODE_GO_API_KEY` / `OPENCODE_API_KEY` /
`DEEPSEEK_API_KEY` / `CODEX_ACCESS_TOKEN` 等),程序自动使用。
总览页「显示模型」条与左侧导航可过滤/切换视图,顶栏「刷新」立即拉取。

ChatGPT Codex 凭据(三选一):
- 使用官方 Codex CLI 登录过(`codex login`,ChatGPT 账号)即可,程序自动读取
  `~/.codex/auth.json`,access token 过期时自动刷新并回写;
- 或在「设置 → 账户」粘贴 `__Secure-next-auth.session-token` 会话 Cookie;
- 或设置环境变量 `CODEX_ACCESS_TOKEN` / `CODEX_SESSION_TOKEN`。

CLI 保留:`dist\aum-cli\aum-cli.exe`(或 `python cli_entry.py`);`--json` 输出机器可读 JSON。

GUI 参数(`launcher.py`):`--config PATH`、`--refresh SECONDS`、
`--port N`、`--no-tray`、`--no-auto-refresh`、`--minimized`(开机自启)、
`--smoke-test [秒]`、`--settings-file PATH`(测试/便携)。
单实例互斥名可用 `AUM_INSTANCE_MUTEX` 覆盖。

## 凭据与安全

- 设置页输入的 API Key 只写入 `%LOCALAPPDATA%\AIUsageMonitor\credentials.env`
  (创建时用 icacls 收紧为当前用户),仅用于向对应服务官方 API 鉴权;
- 凭据绝不进入主界面、日志、错误报告、截图、snapshot(有端到端测试);
- 也可不用本程序存储,改用环境变量;
- 凭据查找顺序:环境变量 `AUM_<PROVIDER>_<ACCOUNT>_KEY` → 本地凭据库 →
  传统环境变量 / 本地 env 文件(默认账户)。

## 数据与日志

- 设置:`%LOCALAPPDATA%\AIUsageMonitor\settings.json`(语言、显示方式、自启、阈值、账户、单项预警开关)
- 日志:`%LOCALAPPDATA%\AIUsageMonitor\aum.log`(Rotating,不含凭据;`AUM_LOG_DIR` 可覆盖)
- 旧版 `config.json`(EXE 同目录 / `AUM_CONFIG` / `--config`)仍支持,用于 provider 级开关
- 单实例互斥名可用 `AUM_INSTANCE_MUTEX` 覆盖(测试/CI 并行 smoke 用)

## 架构

```
providers/(opencode_go, opencode_zen, codex, deepseek, openrouter, moonshot)  ← 唯一第三方 API 访问点(带凭据)
   │   每个 (provider, account) 一个实例,缓存/限速/失败全隔离
monitor.py  (并发、隔离执行所有 Provider)
   │
gui/controller.py  UsageController  ← GUI 唯一后端入口(后台线程刷新,
   │                                  JSON-safe snapshot,无凭据;账户/凭据管理 API)
gui/app.py         Tk 视图          ← 只渲染 snapshot;禁止 import 后端/HTTP/凭据
gui/settings_window.py / help_window.py / tray.py / quickpanel.py / hover.py / i18n.py
alerts.py  预警引擎(阈值语义:百分比/金额/状态;单项开关;去重+冷却+恢复)
settings.py 应用设置持久化;credentials.py 本地凭据库;autostart.py 开机自启
```

安全契约(测试强制):
1. snapshot 记录只允许白名单字段(`ALLOWED_RECORD_KEYS`)
2. 真实密钥认证的 Provider 产出的 snapshot JSON 中不出现该密钥(端到端)
3. `app.py` 直接 import 禁止出现 providers / http / credentials / monitor(静态检查)

## 测试

```bash
python -m unittest discover -s tests
```

241 个用例:HTTP 重试/退避/超时/Retry-After、Go/Zen/Codex/DeepSeek/OpenRouter/Moonshot
解析与错误处理、账户隔离、预警引擎(阈值/单项开关/去重/冷却/恢复)、设置持久化、
凭据库与查找优先级、i18n 完整性、snapshot 契约、凭据隔离、视图 import 契约、
Tk 渲染与端到端刷新、设置/帮助/托盘组件、托盘悬停检测、更多模型入口
(不模拟鼠标点击)。

## 打包为 Windows EXE

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

产物(`dist/`,onedir 布局,双击 EXE 即运行、无需解压临时文件):
`OpenCodeUsageMonitor\OpenCodeUsageMonitor.exe`(窗口版)、
`aum-cli\aum-cli.exe`(控制台)。要求:本机 Python 3.11 + pyinstaller + pillow + pystray
(均已安装)。打包后不依赖 Python/Node.js 等开发环境。

## 项目结构

```
usage_monitor/
  cli.py / __main__.py   CLI(表格/JSON/--watch)
  config.py              配置(JSON + 环境变量)
  settings.py            应用设置(语言/显示/自启/阈值/账户)
  credentials.py         凭据查找 + 本地凭据库(ACL 收紧)
  autostart.py           开机自启(HKCU Run)
  models.py              UsageRecord / ProviderFailure(含 account_id)
  base.py                Provider 基类(账户化凭据/缓存/限流/graceful failure)
  http.py                HTTP 客户端(timeout/retry/backoff/jitter/Retry-After)
  cache.py               TTL 缓存 + 每 (provider,account) 限流器
  monitor.py             并发执行所有 Provider 实例,互相隔离
  alerts.py              额度预警引擎
  notifier.py            通知接口(log/null)
  providers/
    opencode_go.py       OpenCode Go usage(5h/weekly/monthly)
    opencode_zen.py      OpenCode Zen balance(官方 relay 探测)
    codex.py             ChatGPT Codex/Go usage(primary/secondary 窗口 +
                        credits;会话 Cookie / access token / ~/.codex/auth.json,
                        自动刷新令牌)
    deepseek.py          DeepSeek balance(官方 user/balance)
    openrouter.py        OpenRouter credits(官方 auth/key)
    moonshot.py          Moonshot (Kimi) balance(官方 users/me/balance)
  gui/
    app.py               Tk 主窗口(整体状态英雄条 + 汇总卡片:服务名 + 各窗口剩余百分比/进度条 + 重置时间)
    controller.py        UsageController(刷新线程 + snapshot + 账户/凭据管理)
    settings_window.py   设置(通用/预警/账户)
    help_window.py       使用说明
    tray.py              托盘(动态菜单/气球通知/图标矩形)
    quickpanel.py        悬停速览面板(极光暗色、纯百分比 + 状态圆点 + 快捷操作)
    hover.py             托盘悬停检测(ctypes 轮询)
    i18n.py              中/英双语
    format.py            纯格式化(无 tkinter 依赖)
    theme.py             「极光之夜」暗色主题:统一配色 + ttk(clam)样式
    icon.py              内存绘制图标(托盘/窗口/EXE)
gui_entry.py / cli_entry.py   PyInstaller 入口
build_exe.ps1                 一键打包脚本
recon/                        数据源侦察证据
tests/                        241 项测试
```
