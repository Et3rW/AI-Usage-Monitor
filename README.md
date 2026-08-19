# AI Usage Monitor

> Windows desktop monitor for AI service quotas, balances, alerts, and accounts.
>
> Windows 桌面 AI 服务额度、余额、预警与账户监控器。

AI Usage Monitor is a local-first Windows desktop application. It combines a React dashboard, a Python API/backend, a system-tray resident shell, and a command-line interface to monitor multiple AI providers from one place.

AI Usage Monitor 是一款本地优先的 Windows 桌面应用，将 React 仪表盘、Python 后端 API、系统托盘常驻程序和命令行工具组合在一起，统一监控多个 AI 服务。

## Features / 功能

- Modern React dashboard with overview, services, statistics, alerts, settings, help, and account pages.
  现代 React 仪表盘，包含总览、服务、统计、预警、设置、帮助和账户页面。
- Windows system-tray resident mode with status preview, refresh, settings, and exit actions.
  Windows 系统托盘常驻，支持状态预览、刷新、设置和退出。
- OpenCode Go, OpenCode Zen, ChatGPT Codex, DeepSeek, OpenRouter, Moonshot/Kimi, and OpenAI providers.
  支持 OpenCode Go、OpenCode Zen、ChatGPT Codex、DeepSeek、OpenRouter、Moonshot/Kimi 和 OpenAI。
- Multiple accounts per provider, with independent status and credentials.
  每个服务支持多个账户，状态和凭据彼此独立。
- Threshold-based alerts with Windows notifications and recovery suppression.
  支持按阈值预警，并通过 Windows 通知提醒；恢复前不会重复提醒。
- Chinese and English interface.
  支持中文和 English 界面。
- Dark, light, and system-following themes.
  支持深色、浅色和跟随系统主题。
- Local credential storage; credentials are not rendered in the UI or written to logs.
  凭据保存在本机，不在界面显示，也不写入日志。
- Retry, timeout, rate limiting, TTL cache, and isolated provider failures.
  具备重试、超时、限速、TTL 缓存和服务隔离失败处理。
- Optional startup launch and command-line JSON output.
  支持开机自启和命令行 JSON 输出。

## Supported providers / 支持的服务

| Provider / 服务 | Data / 展示内容 |
|---|---|
| OpenCode Go | 5-hour, weekly, and monthly usage / 5 小时、周、月用量 |
| OpenCode Zen | Account and balance status / 账户与余额状态 |
| ChatGPT Codex | Primary/secondary usage and credits / 主额度、次额度和 Credits |
| DeepSeek | Account balance in CNY / 人民币余额 |
| OpenRouter | Remaining monthly credits / 当月剩余 Credits |
| Moonshot / Kimi | Account balance in CNY / 人民币余额 |
| OpenAI | Account balance in USD (platform session key) / 美元余额（平台会话密钥） |

## Architecture / 架构

```text
React frontend / React 前端: aum-fe-pi/
                  │
                  ▼
FastAPI API / FastAPI 后端: api/
                  │
                  ▼
Core monitor / 核心监控: usage_monitor/
                  │
                  ▼
Provider adapters / 服务适配器: usage_monitor/providers/

Desktop shell / 桌面壳: launcher.py + desktop_window.py + desktop_tray.py
CLI / 命令行: cli_entry.py
```

The provider modules are the only layer that talks to third-party service APIs. The UI consumes JSON-safe snapshots from the backend and does not handle provider credentials directly.

第三方 API 访问集中在 provider 模块中。UI 只消费后端提供的 JSON-safe 状态快照，不直接处理服务凭据。

## Run from source / 源码运行

Requirements / 环境要求:

- Windows 10/11
- Python 3.11+
- Node.js 20+ for frontend development
- Microsoft Edge WebView2 Runtime for the native desktop window

```bash
# Start the desktop application / 启动桌面应用
python launcher.py

# Start only the API / 仅启动后端 API
python -m api

# Start the legacy Tk interface / 启动保留的旧 Tk 界面
python -m usage_monitor.gui

# CLI JSON output / CLI JSON 输出
python cli_entry.py --json
```

Build the Windows executable / 构建 Windows EXE:

```powershell
powershell -ExecutionPolicy Bypass -File tools/build_exe.ps1
```

## Configuration and data / 配置与数据

- Settings / 设置: `%LOCALAPPDATA%\AIUsageMonitor\settings.json`
- Credentials / 凭据: `%LOCALAPPDATA%\AIUsageMonitor\credentials.env`
- Logs / 日志: `%LOCALAPPDATA%\AIUsageMonitor\aum.log`
- Example configuration / 配置示例: `config.example.json`

You may also provide provider credentials through environment variables. Never commit real API keys, cookies, or credential files.

也可以通过环境变量提供服务凭据。请勿提交真实 API Key、Cookie 或凭据文件。

## Project structure / 项目结构

- `aum-fe-pi/` — React frontend source / React 前端源码
- `api/` — FastAPI routes and server / FastAPI 路由与服务
- `usage_monitor/` — monitoring core and provider adapters / 监控核心与服务适配器
- `launcher.py` — desktop application entry / 桌面应用入口
- `desktop_window.py` — native WebView2 window / 原生 WebView2 窗口
- `desktop_tray.py` — system-tray integration / 系统托盘集成
- `tests/` — automated tests / 自动化测试
- `tools/` — build and verification scripts / 构建与验证脚本

## Safety and scope / 安全与范围

This project only reads quota, balance, and account-status information from provider APIs. It does not send prompts or perform model inference on your behalf. Use each provider according to its terms of service.

本项目只读取服务 API 的额度、余额和账户状态，不代替用户发送提示词，也不执行模型推理。请遵守各服务的使用条款。

## License / 许可证

This repository is released under the MIT License. See `LICENSE` if present.

本仓库采用 MIT 许可证发布；如仓库中存在 `LICENSE` 文件，请以该文件为准。
