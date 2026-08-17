# AI Usage Monitor — 单文件桌面版(Pi 前端)

把 **REST API 后端**(`api/` + 复用的 `usage_monitor/`)和 **Pi 版前端**
(Vite 构建的 React 应用)合成为一个 **单个 exe** 桌面应用:

- 双击 `AIUsageMonitor.exe` → 自动启动 API 服务(默认 `127.0.0.1:8000`,
  端口被占用时自动顺延)并打开一个 **原生桌面窗口** 显示监控看板:
  **不打开网页浏览器、没有控制台黑窗口**(exe 为 windowed 构建);
- 前端与 API **同源**:页面和接口都在 `http://127.0.0.1:8000`,前端请求
  走相对路径 `/api/...`(构建产物中写死的绝对地址已被打成相对路径),
  无 CORS 问题、无跨端口隐患;
- 一个进程、一个端口,关掉窗口即退出(服务随之停止)。

## 桌面窗口策略(按顺序尝试,都不是默认浏览器)

| 优先级 | 方式 | 说明 |
|---|---|---|
| 1 | pywebview(内嵌 Edge WebView2) | 仓库已离线 vendor `build/gui-vendor`(pywebview + pythonnet + clr_loader + WebView2 .NET interop),无需联网安装 |
| 2 | `desktop_window.py`(ctypes 直调 WebView2) | 纯标准库实现,加载 `WebView2Loader.dll`(exe 同目录 / Office 安装目录 / WebView2 运行时目录 / System32 / PATH) |
| 3 | 浏览器 app-mode(`msedge.exe --app=` 等) | 无地址栏、无标签页的应用窗口,外观接近桌面软件 |
| 4 | 默认浏览器 | 仅当以上全部不可用时的最后手段 |

环境变量:`AUM_DESKTOP_MODE=webview2|appmode|browser|auto` 强制指定策略;
`AUM_WEBVIEW2_LOADER` 指定 WebView2Loader.dll 路径;
`AUM_BROWSER` 指定 app-mode 用浏览器 exe。

## 目录结构

```
AIUsageMonitor.spec        PyInstaller 打包配置(onefile, windowed: 无控制台)
launcher.py                桌面入口:起 uvicorn + 开桌面窗口(四级策略)
desktop_window.py          兜底窗口宿主:ctypes WebView2 / 浏览器 app-mode
web/                       前端静态产物(从 aum-fe-pi/dist 复制,已打同源补丁)
api/                       后端(api/static.py:SPA 静态服务)
tools/
  build_exe.ps1            一键打包脚本
  pyi-wheels/              离线 PyInstaller 6.22 + hooks-contrib 等 wheel
  icon.ico                 exe 图标
build/
  pyi-vendor/              解压后的 PyInstaller 离线依赖
  gui-vendor/              vendor 的 pywebview/pythonnet/clr_loader 等
dist/AIUsageMonitor.exe    最终产物
```

## 快速开始

```powershell
# 1. 打包(在仓库根目录;用 -RefreshWeb 重新从前端 dist 同步 web/)
powershell -ExecutionPolicy Bypass -File tools/build_exe.ps1 -RefreshWeb

# 2. 运行
.\dist\AIUsageMonitor.exe
```

双击 exe 后:桌面窗口打开监控看板(无浏览器、无控制台)→
服务/余额/用量/统计/预警数据正常展示;关闭窗口即退出。
日志写在 `%LOCALAPPDATA%\AIUsageMonitor\desktop.log`。

## 打包脚本

`tools/build_exe.ps1` 做的事:

1. **同步前端**(`-RefreshWeb` 时):从 `..\aum-fe-pi\dist` 复制到 `web/`,
   并把构建产物里写死的 API 基址 `http://127.0.0.1:8000` 改为相对路径
   (只改请求基址常量,侧边栏地址展示保持不变)。
2. **离线解压 PyInstaller**:`tools/pyi-wheels/` 存放 PyInstaller 6.22
   及其依赖 wheel,解压到 `build/pyi-vendor` 并加入 `PYTHONPATH`——
   **本机无外网也能构建**。
3. **PyInstaller onefile + windowed**:`AIUsageMonitor.spec` 以
   `launcher.py` 为入口、`web/` 为数据、`console=False`(无控制台黑窗口),
   输出单个 `dist\AIUsageMonitor.exe`。

常用参数:

```powershell
tools/build_exe.ps1 -RefreshWeb        # 重新从前端产物同步 web/ 再打包
tools/build_exe.ps1 -SkipClean         # 保留 PyInstaller 中间产物,加速迭代
```

## 运行行为

| 项目 | 说明 |
|---|---|
| 监听地址 | `127.0.0.1:8000`,被占用时依次尝试 8001…8009 |
| 桌面窗口 | 原生窗口(WebView2),无浏览器工具栏/标签页;关窗即退出 |
| 配置 | 与桌面版一致:`config.json` 放在 exe 同目录即可被发现;设置存于 `%LOCALAPPDATA%\AIUsageMonitor\settings.json` |
| 日志 | `%LOCALAPPDATA%\AIUsageMonitor\desktop.log`(windowed 无控制台输出) |
| 前端路由 | `/` 返回页面;`/services`、`/statistics`、`/alerts`、`/settings` 等 SPA 路由刷新不 404 |
| API 语义 | `/api/*` 未知路径仍返回统一 JSON 404 信封;`/docs` OpenAPI 文档保留 |
| 凭据 | 与桌面版相同:只来自环境变量/本地凭据库,绝不进入任何 API 响应 |

## 后端静态服务(改动点)

- `api/static.py`:`mount_static(app)` 在 API 路由之后注册一个兜底
  `GET /{full_path:path}`——`web/` 里有同名文件就返回文件,否则回退
  `index.html`(SPA 兜底);`/api/*` 未命中路由时保持 JSON 404 信封。
- `api/app.py`:`create_app()` 末尾调用 `mount_static(app)`(web/ 缺失时
  自动跳过,纯 API 模式不受影响)。
- `GET /api/info`:`GET /` 原本的服务信息 JSON 移到 `/api/info`(根路径
  现在返回前端页面);README_API.md 与测试已同步更新。

## 开发/自测

```powershell
python launcher.py                  # 开发模式:等价于双击 exe(日志同时打到控制台)
python desktop_window.py http://127.0.0.1:8000/   # 单独自测窗口宿主
python -m unittest discover -s tests -p "test_api.py" -v   # 28 个 API 用例
python -m api --smoke               # 真实 HTTP 自测
```

## 已知限制

- 单实例端口检测有极小竞态(检查到端口空闲后瞬间被占用,会启动失败),
  双击一次即可;多次双击会各占一个端口。
- WebView2 内嵌窗口依赖本机已装 Edge WebView2 Evergreen 运行时
  (Windows 10/11 一般自带);缺失时自动降级为浏览器 app-mode 窗口。
