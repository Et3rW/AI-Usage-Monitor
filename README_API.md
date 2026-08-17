# AI Usage Monitor — REST API 后端服务

把 `usage_monitor/`(providers 监控逻辑、预警引擎、设置持久化)原样复用到
独立 REST API 服务,供未来重新设计的前端使用。**技术栈无关**:纯 JSON
HTTP 接口,任何前端(Node/Vue/React/小程序…)都可以对接。不含任何 UI 代码。

- 复用同一套 providers:`opencode-go` / `opencode-zen` / `codex` /
  `deepseek` / `openrouter` / `moonshot`(监控、余额/用量、预警、设置)
- 统一响应/错误格式 + 健康检查(World Archive 后端模式)
- 后台自动刷新(间隔取自设置),也可手动触发
- 凭据安全与桌面版一致:API Key 只来自环境变量 / 本地凭据库 / Codex
  auth.json,**绝不进入任何 API 响应**

## 技术栈

| 组件 | 选择 |
|---|---|
| 语言 | Python 3.11(与现有后端同一语言,直接复用 providers) |
| Web 框架 | FastAPI(已安装 0.133.x)+ uvicorn(0.41.x) |
| 依赖复用 | `usage_monitor`(monitor / providers / settings / alerts) |
| 测试 | 标准库 unittest + fastapi TestClient(无需 pytest) |

## 启动方式

```bash
# 1. 启动服务(默认 127.0.0.1:8000)
python -m api

# 常用参数
python -m api --host 0.0.0.0 --port 9000   # 监听所有网卡,自定义端口
python -m api --settings-file ./settings.json   # 指定设置文件(默认
                                       #   %LOCALAPPDATA%\AIUsageMonitor\settings.json)
python -m api --config ./config.json     # provider 级开关/参数(与桌面版相同)
python -m api --no-auto-refresh          # 关闭后台自动刷新(只用手动触发)
python -m api --cors-origins https://app.example.com,http://localhost:5173
                                         # 浏览器前端 CORS 白名单(默认 *)
```

- 交互式 API 文档(OpenAPI):启动后访问 `http://127.0.0.1:8000/docs`
- 服务信息: `GET /api/info`
- 健康检查: `GET /health`
- 前端页面: `GET /`(仅当仓库含 `web/` 前端产物时启用,见 README_DESKTOP.md)

凭据沿用桌面版的查找顺序(环境变量 `AUM_<PROVIDER>_<ACCOUNT>_KEY` →
本地凭据库 → 传统环境变量 / 本地 env 文件),无需额外配置。

### 自测

```bash
python -m unittest discover -s tests -p "test_api.py" -v   # 24 个 API 用例
python -m api --smoke    # 启动真实 HTTP 服务,逐项调用主要端点与错误处理
```

## 统一响应格式

所有端点返回同一个信封:

```jsonc
// 成功(2xx)
{ "ok": true, "data": { ... }, "error": null }

// 失败(4xx/5xx)
{ "ok": false, "data": null, "error": { "code": "NOT_FOUND", "message": "...", "details": { ... } } }
```

HTTP 状态码保持语义;`error.code` 是稳定的机器可读错误码:

| HTTP | code | 含义 |
|---|---|---|
| 400 | `BAD_REQUEST` / `VALIDATION_ERROR` | 请求语义错误(如重复账户) |
| 404 | `NOT_FOUND` | 路由或资源不存在 |
| 405 | `METHOD_NOT_ALLOWED` | 方法不允许 |
| 409 | `CONFLICT` | 刷新已在运行 |
| 422 | `VALIDATION_ERROR` | 请求体/参数校验失败(未知字段、类型错误) |
| 500 | `INTERNAL_ERROR` | 未预期异常 |

## API 清单

### `GET /health` — 健康检查

```jsonc
{ "ok": true, "data": {
  "status": "ok", "version": "1.0.0", "service_ready": true,
  "refresh": { "started_at": "...", "last_refresh_at": "...",
               "refresh_count": 3, "busy": false } } }
```

### `GET /api/services` — 各服务状态 / 余额 / 用量

可选查询参数:`?provider=deepseek`(按 provider id 过滤,无匹配返回 404)。

```jsonc
{ "ok": true, "data": {
  "updated_at": "2026-08-16T15:05:29+00:00",
  "refresh": { "started_at": "...", "finished_at": "...", "elapsed_ms": 12, "error": null },
  "services": [
    { "provider": "opencode-go", "account_id": "main", "account": "OpenCode Go",
      "enabled": true,
      "status": "ok",            // ok | warning | error | unavailable | disabled
      "error": null,
      "records": [               // 归一化的用量/余额记录
        { "provider": "opencode-go", "account": "OpenCode Go", "account_id": "main",
          "resource": "5h", "used": 2.0, "limit": 100.0, "remaining": 98.0,
          "percentage": 2.0, "reset_at": "2026-08-15T14:34:51+00:00",
          "updated_at": "...", "status": "ok", "error": null,
          "meta": { "description": "...", "official_status": "ok", "source": "..." } },
        { "resource": "weekly", ... }, { "resource": "monthly", ... }
      ] } ] } }
```

`status` 取值:单个账户任一记录异常 → `warning`/`error`;拉取完全失败 →
`error`;无数据 → `unavailable`;设置/配置中禁用 → `disabled`。

### `GET /api/statistics` — 聚合统计

```jsonc
{ "ok": true, "data": {
  "updated_at": "...", "refresh": { ... },
  "summary": {
    "services_registered": 6, "services_enabled": 2,
    "service_status": { "ok": 2, "error": 0, "disabled": 4 },
    "records_total": 6, "records_by_status": { "ok": 6 },
    "provider_failures": 0, "active_alerts": 1, "alert_history_size": 1 },
  "usage": {
    "worst_remaining_percent":   // 剩余百分比最小的额度窗口
      { "provider": "opencode-go", "account_id": "main", "resource": "5h",
        "remaining_percent": 15.0 },
    "lowest_balance":            // 余额最低的账户(带币种)
      { "provider": "deepseek", "account_id": "main", "resource": "balance",
        "remaining": 8.5, "currency": "CNY" } },
  "by_provider": [ { "provider": "opencode-go", "account_id": "main",
                     "account": "OpenCode Go", "enabled": true,
                     "status": "ok", "records": 3 } ] } }
```

### `GET /api/settings` — 读取设置

返回与桌面版 `settings.json` 同构的数据(语言、显示方式、主题、刷新间隔、
阈值、单项预警开关、账户列表等)。**绝不含任何 API Key**。

### `PUT /api/settings` — 更新设置(部分更新)

只修改请求体中出现的字段;未知字段一律 422 拒绝(防止拼写错误静默产生
脏配置)。更新成功后自动重建 providers 并触发后台刷新。

```bash
curl -X PUT http://127.0.0.1:8000/api/settings \
  -H 'Content-Type: application/json' \
  -d '{
    "display_mode": "percent",
    "refresh_interval": 120,
    "thresholds": { "opencode-go.5h": 15, "deepseek.balance": 10 },
    "alert_items_enabled": { "opencode-go.weekly": false },
    "alerts_enabled": true,
    "accounts": [
      { "provider": "opencode-go", "id": "main", "name": "OpenCode Go", "enabled": true },
      { "provider": "deepseek",    "id": "work", "name": "Work",         "enabled": true }
    ]
  }'
```

`accounts` 是整体对账语义:缺失的删除、新增的添加、已存在的更新名称/开关
(与桌面版设置窗口能力一致)。非法值(重复账户、非法 id)返回 400/422。

支持字段:`language`(zh|en)、`display_mode`(bar|percent)、
`theme`(dark|light|system)、`start_on_boot`、`minimize_to_tray`、
`alerts_enabled`、`refresh_interval`(≥15 秒)、`alert_cooldown_minutes`(≥0)、
`thresholds`(provider.resource → 数值)、`alert_items_enabled`、
`hidden_cards`、`accounts`。

### `GET /api/alerts` — 预警状态

```jsonc
{ "ok": true, "data": {
  "enabled": true, "cooldown_minutes": 30,
  "active": [   // 当前低于阈值、正在预警中的项目(恢复后消失)
    { "provider": "opencode-go", "account_id": "main", "resource": "5h",
      "value": 10.0, "kind": "numeric" } ],   // kind: numeric | state
  "history": [ // 最近触发的预警(有界环形缓冲,最多 100 条)
    { "provider": "opencode-go", "account_id": "main", "resource": "5h",
      "title": "AI Usage Monitor", "message": "OpenCode Go (main) 5h quota remaining 10%, ..." } ] } }
```

### `POST /api/refresh` — 手动触发一次刷新

同步执行所有启用 provider(互相隔离:单个失败不影响其他),返回本次刷新
摘要。若已有刷新在运行,返回 409 `CONFLICT`。注意:providers 自带
最小调用间隔限流(默认 60s,与桌面版一致),短时间内重复触发会被限速。

### `GET /api/providers` — 已注册 provider 元数据

供未来设置界面使用:显示名、资源、阈值默认值、凭据提示、环境变量
**名称**(绝不返回凭据值)。

### `GET /api/info` — 服务信息

名称、版本、端点清单、`/docs` 地址、运行时长。
(原 `GET /` 的 JSON 信息;单文件桌面版中 `GET /` 返回前端页面,见
README_DESKTOP.md。)

## 架构与复用

```
api/                          ← 新增的 headless 后端
  app.py         FastAPI 应用工厂(路由 + 统一错误处理 + CORS)
  service.py     AUMService:后台刷新线程 + 快照 + 统计 + 预警历史
  routers/       services / statistics / settings / alerts / system
  server.py      CLI 入口(python -m api),含 --smoke 自测
  smoke.py       真实 HTTP 服务自测(启动/调用/错误处理)
usage_monitor/                ← 原样复用(仅新增 3 个只读小方法)
  providers/     6 个 provider(唯一第三方 API 访问点,带凭据隔离)
  monitor.py     并发执行所有 provider,互相隔离
  alerts.py      + active_alerts()   预警引擎状态只读视图
  settings.py    + set_account_name() 账户改名
  cache.py       + clear_rate_limiters() 测试/自测钩子
tests/test_api.py             24 个 API 自测用例
```

`AUMService` 与桌面版 `UsageController` 走同一条路径:同一份
config/settings、同一份 snapshot 结构(`make_snapshot`)、同一套 provider
并发隔离契约——只是去掉 Tk、换成线程安全的 `snapshot()` 访问器。

## 安全说明

- API 响应中的记录字段有白名单(`ALLOWED_RECORD_KEYS`),凭据永不进入
  snapshot / statistics / alerts;
- `PUT /api/settings` 拒绝未知字段,`api_key`/`OPENCODE_*` 等凭据字段
  直接 422;
- 本服务默认只监听 `127.0.0.1`;对外暴露时请自行加鉴权(如反向代理 +
  token),当前版本无内置认证。
