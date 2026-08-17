# AI Usage Monitor — Frontend

AI 服务额度监控桌面应用的 Web 前端。真实连接本地监控服务
(`http://127.0.0.1:8000`，冻结契约)，用于快速回答：还剩多少额度、哪个服务快用完、
哪个额度窗口最危险、何时重置、当前是否有异常。

## 技术栈

| 层 | 选择 |
|---|---|
| 框架 | React 19 + TypeScript |
| 构建 | Vite 8（dev server + 生产构建） |
| 状态 | Zustand（connection / services / statistics / alerts / settings 分片） |
| 路由 | react-router-dom（HashRouter，适配文件/桌面壳场景） |
| 图表 | Recharts（统计页按路由懒加载） |
| 样式 | 原生 CSS + CSS 变量（浅色 / 深色 / 跟随系统 三主题） |
| 本地趋势 | localStorage 轻量快照（仅存最近 30 天 / 4000 条） |

## 运行方式

```bash
npm install
npm run dev        # 开发服务器 → http://localhost:5199
npm run build      # 类型检查 + 生产构建 → dist/
npm run preview    # 预览生产构建 → http://localhost:4180
```

后端默认地址 `http://127.0.0.1:8000`，可用环境变量覆盖：

```bash
VITE_API_BASE=http://127.0.0.1:9000 npm run dev
```

## 目录结构

```
src/
  api/        client（统一信封/HTTP 校验、错误规范化）+ 各端点封装
  models/     TypeScript 领域模型（与冻结契约对齐）
  stores/     app（启动/轮询/手动刷新编排）+ 5 个数据分片
  utils/      format（数字/时间/倒计时）、status（状态机与危险排序）、trend（本地采样）、errors
  i18n/       zh / en 双语文案
  hooks/      useNow（倒计时每分钟刷新）
  components/ Layout / Sidebar / TopBar / ServiceCard / QuotaCard / UsageBar /
              StatusBadge / AlertTag / MetricCard / Countdown / TrendChart /
              EmptyState / ErrorState / LoadingSkeleton / RefreshIndicator / Toggle
  pages/      总览 / 服务 / 服务详情 / 统计 / 预警 / 设置
```

## 关键设计

- **统一请求层**：同时校验 HTTP 状态码与 `ok` 信封；409 → “刷新正在进行中”，
  422 → 字段校验错误，500 → 服务暂时不可用；不展示后端原始堆栈。
- **轮询**：启动先 `/health`，成功后再拉主数据；按设置 `refresh_interval`（≥15s）
  自动轮询；页面隐藏时降频；并发重叠请求自动去重。
- **手动刷新**：`POST /api/refresh`，遇 409 等待后端空闲后自动续拉数据。
- **危险排序**：耗尽/严重 → 预警 → 异常 → 正常但偏低 → 正常 → 停用；
  同层级内保持设置中的账户顺序（稳定排序）。
- **趋势**：每次成功获取 `/api/services` 后写入本地快照；图表明确标注
  “数据基于本机本地采样”，数据不足显示“趋势数据积累中”，不伪造历史。
- **设置**：打开时读取 `/api/settings`；保存仅提交用户修改过的字段
  （`accounts` 按整体对账语义提交完整列表）；保存成功后自动重新请求
  settings / services / statistics / alerts。
- **主题**：light / dark / system 三档，深色主题独立调色（背景层级、边框、状态色、图表网格）。

## 验证

真实运行后端（`python -m api`，127.0.0.1:8000）+ 前端 dev/preview，
使用 headless Edge 逐路由加载并断言（无模拟点击）：

- 总览 / 服务 / 详情 / 统计 / 预警 / 设置 全部渲染真实接口数据
- 无 console 错误、无未捕获异常、无失败请求
- 趋势快照写入 localStorage；图表在有足够采样时绘制折线
- 深色主题 CSS 变量生效；倒计时按重置时间正确格式化
- 生产构建（`vite preview`）同样全绿
