"""desktop_window.py — 原生桌面窗口宿主(替代"打开浏览器")。

把打包好的 Pi 前端(由后端 API 在 http://127.0.0.1:<port>/ 提供)显示在
一个真正的桌面窗口里,而不是用户的默认浏览器。按顺序尝试三种策略:

1. 内嵌 WebView2(首选)
   用 ctypes 直接调用 Microsoft Edge WebView2 运行时(Chromium)的 COM
   接口,在自建 Win32 窗口里承载看板页面。无浏览器工具栏、无标签页、
   无控制台黑窗口,关窗即退出,单进程。
   前提:系统装有 WebView2 Evergreen 运行时(Windows 10/11 一般自带),
   且能找到 WebView2Loader.dll(exe 同目录、Office 安装目录、WebView2
   运行时目录、System32/SysWOW64、PATH)。

2. 浏览器 app-mode(兜底)
   msedge.exe / chrome.exe --app=<url>:无地址栏、无标签页的应用窗口,
   外观接近桌面软件。

3. 默认浏览器(最后手段)
   webbrowser.open,仅当上面两种都不可用时。

环境变量:
  AUM_DESKTOP_MODE   webview2 | appmode | browser | auto(默认)
  AUM_WEBVIEW2_LOADER  指定 WebView2Loader.dll 的完整路径(可选)
  AUM_BROWSER          指定 app-mode 用浏览器 exe(可选)
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from ctypes import wintypes
from ctypes import (POINTER, Structure, byref, c_int, c_long, c_ssize_t,
                    c_uint, c_ulong, c_void_p, c_wchar_p, cast, pointer)
from pathlib import Path

log = logging.getLogger("aum.desktop")

# ---------------------------------------------------------------------------
# Win32 常量/类型
# ---------------------------------------------------------------------------

LRESULT = c_ssize_t
WPARAM = c_ssize_t
LPARAM = c_ssize_t
HWND = c_void_p

WM_DESTROY = 0x0002
WM_SIZE = 0x0005
WM_CLOSE = 0x0010
WM_APP = 0x8000
WM_APP_OPEN = WM_APP + 1      # 环境创建完成,UI 线程去创建控制器
WM_APP_FALLBACK = WM_APP + 2  # 看门狗超时,放弃 WebView2
WM_APP_HIDE = WM_APP + 3      # 系统托盘:隐藏窗口(最小化到托盘)
WM_APP_SHOW = WM_APP + 4      # 系统托盘:显示并前置窗口
WM_APP_NAV = WM_APP + 5       # 系统托盘:导航到新路径(state.nav_target)
WM_APP_EXIT = WM_APP + 6      # 系统托盘:真正退出(结束消息循环)

SW_HIDE = 0
SW_SHOW = 5
WS_OVERLAPPEDWINDOW = 0x00CF0000
IDC_ARROW = 32512

class RECT(Structure):
    _fields_ = [
        ("left", c_long), ("top", c_long),
        ("right", c_long), ("bottom", c_long),
    ]


class WNDCLASSW(Structure):
    _fields_ = [
        ("style", c_uint),
        ("lpfnWndProc", ctypes.c_void_p),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", HWND),
        ("hIcon", HWND),
        ("hCursor", HWND),
        ("hbrBackground", HWND),
        ("lpszMenuName", c_wchar_p),
        ("lpszClassName", c_wchar_p),
    ]


class MSG(Structure):
    _fields_ = [
        ("hwnd", HWND),
        ("message", c_uint),
        ("wParam", WPARAM),
        ("lParam", LPARAM),
        ("time", c_ulong),
        ("pt", ctypes.c_long * 2),
    ]


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

user32.RegisterClassW.restype = wintypes.ATOM
user32.RegisterClassW.argtypes = [POINTER(WNDCLASSW)]
user32.CreateWindowExW.restype = HWND
user32.CreateWindowExW.argtypes = [
    c_uint, c_wchar_p, c_wchar_p, c_uint,
    c_int, c_int, c_int, c_int,
    HWND, HWND, HWND, c_void_p,
]
user32.GetMessageW.restype = ctypes.c_int
user32.GetMessageW.argtypes = [POINTER(MSG), HWND, c_uint, c_uint]
user32.TranslateMessage.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = [POINTER(MSG)]
user32.DispatchMessageW.restype = LRESULT
user32.DispatchMessageW.argtypes = [POINTER(MSG)]
user32.DefWindowProcW.restype = LRESULT
user32.DefWindowProcW.argtypes = [HWND, c_uint, WPARAM, LPARAM]
user32.PostQuitMessage.restype = None
user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.PostMessageW.restype = wintypes.BOOL
user32.PostMessageW.argtypes = [HWND, c_uint, WPARAM, LPARAM]
user32.ShowWindow.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [HWND, c_int]
user32.UpdateWindow.restype = wintypes.BOOL
user32.UpdateWindow.argtypes = [HWND]
user32.DestroyWindow.restype = wintypes.BOOL
user32.DestroyWindow.argtypes = [HWND]
user32.GetClientRect.restype = wintypes.BOOL
user32.GetClientRect.argtypes = [HWND, POINTER(RECT)]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.GetSystemMetrics.argtypes = [c_int]
user32.LoadCursorW.restype = HWND
user32.LoadCursorW.argtypes = [HWND, c_void_p]
user32.SetWindowTextW.restype = wintypes.BOOL
user32.SetWindowTextW.argtypes = [HWND, c_wchar_p]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [HWND]

kernel32.GetModuleHandleW.restype = HWND
kernel32.GetModuleHandleW.argtypes = [c_wchar_p]


WndProcType = ctypes.WINFUNCTYPE(LRESULT, HWND, c_uint, WPARAM, LPARAM)

# COM 方法原型 ---------------------------------------------------------------
VtblQI = ctypes.CFUNCTYPE(c_long, c_void_p, c_void_p, POINTER(c_void_p))
VtblAddRef = ctypes.CFUNCTYPE(c_ulong, c_void_p)
VtblRelease = ctypes.CFUNCTYPE(c_ulong, c_void_p)
VtblInvokeEnv = ctypes.CFUNCTYPE(c_long, c_void_p, c_long, c_void_p)
VtblInvokeCtrl = ctypes.CFUNCTYPE(c_long, c_void_p, c_long, c_void_p)


class _ComStruct(Structure):
    """COM 对象的最小表示:只有一个 vtable 指针。"""
    _fields_ = [("lpVtbl", c_void_p)]


def _slot(iface: int, index: int) -> c_void_p:
    """读取接口 vtable 第 index 个槽的函数指针。"""
    vt = cast(c_void_p(iface), POINTER(c_void_p))
    return vt[index]


def _call(iface: int, index: int, ftype, *args):
    fn = cast(_slot(iface, index), ftype)
    return fn(iface, *args)


# ---------------------------------------------------------------------------
# 状态
# ---------------------------------------------------------------------------

class _State:
    def __init__(self) -> None:
        self.url = ""
        self.hwnd: int | None = None
        self.controller: int | None = None   # ICoreWebView2Controller*
        self.webview: int | None = None      # ICoreWebView2*
        self.env: int | None = None          # ICoreWebView2Environment*
        self.ready = False                   # 控制器就绪且已导航
        self.failed: str | None = None       # 失败原因(None=未失败)
        self.visible = False                 # 主窗口当前是否可见(托盘控制)
        self.nav_target: str | None = None   # 待导航的完整 URL(托盘菜单)
        self.lock = threading.Lock()
        # 保持 COM 对象与 vtable 存活
        self.env_handler: _ComHandler | None = None
        self.ctrl_handler: _ComHandler | None = None
        self._keep: list = []


class _ComHandler:
    """极简 COM 对象:QI(宽松,一律 S_OK)+ AddRef/Release + 一个 Invoke。

    vtable 布局:IUnknown(3 槽)+ Invoke(1 槽)。
    """

    def __init__(self, state: _State, invoke_ftype, invoke_fn) -> None:
        self._state = state
        self._refs = 1
        self._qi = VtblQI(self._query_interface)
        self._addref = VtblAddRef(self._add_ref)
        self._release = VtblRelease(self._release_ref)
        self._invoke = invoke_ftype(invoke_fn)
        self._vtbl = (c_void_p * 4)(
            cast(self._qi, c_void_p),
            cast(self._addref, c_void_p),
            cast(self._release, c_void_p),
            cast(self._invoke, c_void_p),
        )
        self._obj = _ComStruct()
        self._obj.lpVtbl = cast(self._vtbl, c_void_p)
        self.ptr = cast(pointer(self._obj), c_void_p)
        state._keep.append(self)

    def _query_interface(self, this, riid, ppv):
        if ppv:
            ppv[0] = this
        return 0  # S_OK

    def _add_ref(self, this):
        self._refs += 1
        return self._refs

    def _release_ref(self, this):
        self._refs -= 1
        return self._refs


# ---------------------------------------------------------------------------
# WebView2 搜索与加载
# ---------------------------------------------------------------------------

def _candidate_loader_paths() -> list[str]:
    out: list[str] = []
    env = os.environ.get("AUM_WEBVIEW2_LOADER", "").strip()
    if env:
        out.append(env)
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent
    out += [str(base / "WebView2Loader.dll"),
            str(base / "webview2" / "WebView2Loader.dll")]
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    out += [
        os.path.join(pf, "Microsoft Office", "root", "Office16",
                     "WebView2Loader.dll"),
        os.path.join(pf, "Microsoft Office", "root", "Office16",
                     "MSOWCF", "WebView2Loader.dll"),
    ]
    for root in (os.path.join(pf86, "Microsoft", "EdgeWebView",
                              "Application"),
                 os.path.join(pf, "Microsoft", "EdgeWebView",
                              "Application")):
        try:
            vers = sorted(os.listdir(root), reverse=True)
        except OSError:
            continue
        for ver in vers:
            out.append(os.path.join(root, ver, "WebView2Loader.dll"))
    out += [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                         "System32", "WebView2Loader.dll"),
            os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                         "SysWOW64", "WebView2Loader.dll")]
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if d:
            out.append(os.path.join(d, "WebView2Loader.dll"))
    seen: set[str] = set()
    return [p for p in out if not (p in seen or seen.add(p))]


def _find_loader() -> str | None:
    for path in _candidate_loader_paths():
        try:
            if os.path.isfile(path):
                return path
        except OSError:
            continue
    return None


def _runtime_folder() -> str | None:
    """Evergreen WebView2 运行时目录(找 msedgewebview2.exe)。"""
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    root = os.path.join(pf86, "Microsoft", "EdgeWebView", "Application")
    try:
        vers = sorted(os.listdir(root), reverse=True)
    except OSError:
        return None
    for ver in vers:
        cand = os.path.join(root, ver)
        if os.path.isfile(os.path.join(cand, "msedgewebview2.exe")):
            return cand
    return None


# ---------------------------------------------------------------------------
# WebView2 回调
# ---------------------------------------------------------------------------

def _env_created(state: _State, result: int, env_ptr: int) -> int:
    """ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler.Invoke"""
    if result != 0 or not env_ptr:
        state.failed = f"WebView2 environment HRESULT 0x{result & 0xFFFFFFFF:08X}"
        log.error("WebView2 environment creation failed: %s", state.failed)
        if state.hwnd:
            user32.PostMessageW(state.hwnd, WM_APP_FALLBACK, 0, 0)
        return result
    state.env = env_ptr
    log.info("WebView2 environment ready (env=%#x)", env_ptr)
    # 交给 UI 线程创建控制器(必须在有消息泵的 STA 线程上调用)
    ok = user32.PostMessageW(state.hwnd, WM_APP_OPEN, 0, env_ptr)
    log.info("posted WM_APP_OPEN (ok=%s)", bool(ok))
    return 0


def _controller_created(state: _State, result: int, ctrl_ptr: int) -> int:
    """ICoreWebView2CreateCoreWebView2ControllerCompletedHandler.Invoke"""
    log.info("controller callback: result=0x%08X ctrl=%#x",
             result & 0xFFFFFFFF, ctrl_ptr)
    if result != 0 or not ctrl_ptr:
        state.failed = f"WebView2 controller HRESULT 0x{result & 0xFFFFFFFF:08X}"
        log.error("WebView2 controller creation failed: %s", state.failed)
        user32.PostMessageW(state.hwnd, WM_APP_FALLBACK, 0, 0)
        return result
    state.controller = ctrl_ptr
    # ICoreWebView2Controller::put_IsVisible(TRUE)        [vtable 4]
    _call(ctrl_ptr, 4, ctypes.CFUNCTYPE(c_long, c_void_p, c_int), 1)
    state.visible = True
    # ICoreWebView2Controller::put_Bounds(client rect)    [vtable 6]
    rect = RECT()
    user32.GetClientRect(state.hwnd, byref(rect))
    _call(ctrl_ptr, 6, ctypes.CFUNCTYPE(c_long, c_void_p, RECT), rect)
    # ICoreWebView2Controller::get_CoreWebView2           [vtable 22]
    wv = c_void_p()
    hr = _call(ctrl_ptr, 22,
               ctypes.CFUNCTYPE(c_long, c_void_p, POINTER(c_void_p)), byref(wv))
    if hr != 0 or not wv.value:
        state.failed = f"get_CoreWebView2 HRESULT 0x{hr & 0xFFFFFFFF:08X}"
        log.error("failed to get CoreWebView2: %s", state.failed)
        user32.PostMessageW(state.hwnd, WM_APP_FALLBACK, 0, 0)
        return hr
    state.webview = wv.value
    # ICoreWebView2::Navigate(url)                       [vtable 5]
    hr = _call(state.webview, 5,
               ctypes.CFUNCTYPE(c_long, c_void_p, c_wchar_p), state.url)
    if hr != 0:
        state.failed = f"Navigate HRESULT 0x{hr & 0xFFFFFFFF:08X}"
        log.error("WebView2 Navigate failed: %s", state.failed)
        user32.PostMessageW(state.hwnd, WM_APP_FALLBACK, 0, 0)
        return hr
    with state.lock:
        state.ready = True
    log.info("WebView2 controller ready, navigated to %s", state.url)
    return 0


# ---------------------------------------------------------------------------
# 窗口过程
# ---------------------------------------------------------------------------

def _client_rect(hwnd: int) -> RECT:
    rect = RECT()
    user32.GetClientRect(hwnd, byref(rect))
    return rect


def _make_wndproc(state: _State):
    def _controller_visible(visible: bool) -> None:
        """ICoreWebView2Controller::put_IsVisible(vtable 4)."""
        if state.controller:
            try:
                _call(state.controller, 4,
                      ctypes.CFUNCTYPE(c_long, c_void_p, c_int),
                      1 if visible else 0)
            except Exception:  # noqa: BLE001 - cosmetic
                pass

    def _minimize_to_tray_enabled() -> bool:
        """Close-to-tray follows the app setting (settings.json), read on
        every WM_CLOSE so a change in the settings page applies at once.
        Only honored when a tray icon is actually running."""
        if not _ALLOW_MINIMIZE_TO_TRAY:
            return False
        try:
            from usage_monitor.settings import AppSettings

            return bool(AppSettings().load().minimize_to_tray)
        except Exception:  # noqa: BLE001 - fall back to quit-on-close
            log.debug("minimize_to_tray read failed", exc_info=True)
            return False

    def wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_SIZE:
            if state.controller:
                try:
                    _call(state.controller, 6,
                          ctypes.CFUNCTYPE(c_long, c_void_p, RECT),
                          _client_rect(hwnd))
                except Exception:  # noqa: BLE001
                    pass
            return 0
        if msg == WM_APP_OPEN:
            log.info("WM_APP_OPEN received (env=%#x)", state.env)
            env = state.env or c_void_p(lparam).value
            if env:
                handler = state.ctrl_handler
                # 诊断:验证槽 3 是 get_Version(LPWSTR* 输出)
                try:
                    ver = ctypes.c_wchar_p()
                    hr3 = _call(env, 3, ctypes.CFUNCTYPE(
                        c_long, c_void_p, POINTER(ctypes.c_wchar_p)),
                        byref(ver))
                    log.info("slot3 hr=0x%08X version=%r",
                             hr3 & 0xFFFFFFFF, ver.value)
                except Exception as exc:  # noqa: BLE001 - diagnostic
                    log.error("slot3 call failed: %s", exc)
                # ICoreWebView2Environment::CreateCoreWebView2Controller
                # (vtable 4): (HWND, handler) — index 3 was get_Version and
                # never invoked the handler, which is why the page stayed
                # white until the watchdog gave up.
                hr = _call(env, 4, ctypes.CFUNCTYPE(
                    c_long, c_void_p, c_void_p, c_void_p), hwnd, handler.ptr)
                log.info("CreateCoreWebView2Controller hr=0x%08X",
                         hr & 0xFFFFFFFF)
            return 0
        if msg == WM_APP_FALLBACK:
            state.failed = state.failed or "WebView2 watchdog timeout"
            user32.PostQuitMessage(0)
            return 0
        if msg == WM_APP_HIDE:
            state.visible = False
            _controller_visible(False)
            user32.ShowWindow(hwnd, SW_HIDE)
            return 0
        if msg == WM_APP_SHOW:
            state.visible = True
            _controller_visible(True)
            user32.ShowWindow(hwnd, SW_SHOW)
            try:
                user32.SetForegroundWindow(hwnd)
            except Exception:  # noqa: BLE001 - cosmetic
                pass
            return 0
        if msg == WM_APP_NAV:
            target = state.nav_target
            if target and state.webview:
                state.visible = True
                _controller_visible(True)
                user32.ShowWindow(hwnd, SW_SHOW)
                try:
                    _call(state.webview, 5,
                          ctypes.CFUNCTYPE(c_long, c_void_p, c_wchar_p),
                          target)
                except Exception as exc:  # noqa: BLE001 - cosmetic
                    log.warning("navigate to %s failed: %s", target, exc)
            return 0
        if msg == WM_APP_EXIT:
            user32.DestroyWindow(hwnd)
            return 0
        if msg == WM_CLOSE:
            if _minimize_to_tray_enabled():
                user32.PostMessageW(hwnd, WM_APP_HIDE, 0, 0)
            else:
                user32.DestroyWindow(hwnd)
            return 0
        if msg == WM_DESTROY:
            state.visible = False
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)
    return WndProcType(wnd_proc)


def _coinit_apartment_threaded() -> None:
    """Initialize COM as STA on the calling (UI) thread, best-effort."""
    try:
        ole32 = ctypes.WinDLL("ole32", use_last_error=True)
        hr = ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED
        log.info("CoInitializeEx hr=0x%08X", hr & 0xFFFFFFFF)
    except Exception as exc:  # noqa: BLE001 - COM init is best-effort
        log.warning("CoInitializeEx failed: %s", exc)


def _run_webview2(url: str, title: str) -> bool:
    """内嵌 WebView2 承载页面;窗口正常关闭返回 True,失败返回 False。"""
    global _ACTIVE_STATE
    # WebView2 controller creation requires an STA thread with a message
    # pump; without this the CreateCoreWebView2Controller call fails or the
    # completion handler never fires (the page stays white).
    _coinit_apartment_threaded()
    loader = _find_loader()
    if not loader:
        log.warning("WebView2Loader.dll not found — cannot use embedded "
                    "WebView2")
        return False
    runtime = _runtime_folder()
    if not runtime:
        log.warning("WebView2 Evergreen runtime not found")
        return False
    log.info("using WebView2Loader.dll: %s (runtime: %s)", loader, runtime)

    state = _State()
    state.url = url
    _ACTIVE_STATE = state
    state.env_handler = _ComHandler(state, VtblInvokeEnv,
                                    lambda this, r, e: _env_created(state, r, e))
    state.ctrl_handler = _ComHandler(state, VtblInvokeCtrl,
                                     lambda this, r, c: _controller_created(
                                         state, r, c))

    try:
        loader_dll = ctypes.WinDLL(loader)
    except OSError as e:
        log.error("failed to load WebView2Loader.dll: %s", e)
        return False

    fn = getattr(loader_dll, "CreateCoreWebView2EnvironmentWithOptions", None)
    if fn is None:
        log.error("WebView2Loader.dll has no "
                  "CreateCoreWebView2EnvironmentWithOptions export")
        return False
    fn.restype = c_long
    fn.argtypes = [c_wchar_p, c_wchar_p, c_void_p, c_void_p]

    # 用户数据目录(持久化 cookies/localStorage)
    user_data = os.path.join(
        os.environ.get("LOCALAPPDATA", tempfile.gettempdir()),
        "AIUsageMonitor", "WebView2")
    try:
        os.makedirs(user_data, exist_ok=True)
    except OSError:
        pass

    # ---- 注册窗口类 ----
    class_name = "AIUsageMonitorDesktopWindow"
    wnd_proc = _make_wndproc(state)
    wc = WNDCLASSW()
    wc.lpfnWndProc = cast(wnd_proc, c_void_p)
    wc.hInstance = kernel32.GetModuleHandleW(None)
    wc.lpszClassName = class_name
    wc.hCursor = user32.LoadCursorW(None, IDC_ARROW)
    if not user32.RegisterClassW(byref(wc)):
        log.error("RegisterClassW failed (error %d)",
                  ctypes.get_last_error())
        return False

    # ---- 创建窗口(1280x800,居中) ----
    width, height = 1280, 800
    sw = user32.GetSystemMetrics(0)
    sh = user32.GetSystemMetrics(1)
    x = max(0, (sw - width) // 2)
    y = max(0, (sh - height) // 2)
    hwnd = user32.CreateWindowExW(
        0, class_name, title, WS_OVERLAPPEDWINDOW,
        x, y, width, height, None, None, wc.hInstance, None)
    if not hwnd:
        log.error("CreateWindowExW failed (error %d)",
                  ctypes.get_last_error())
        return False
    state.hwnd = hwnd
    user32.ShowWindow(hwnd, SW_SHOW)
    user32.UpdateWindow(hwnd)
    if _START_MINIMIZED:
        user32.ShowWindow(hwnd, SW_HIDE)
        state.visible = False

    # ---- 看门狗:超时未就绪则放弃 WebView2 ----
    def watchdog() -> None:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            with state.lock:
                if state.ready or state.failed:
                    return
            time.sleep(1)
        log.warning("WebView2 did not become ready within 60s")
        user32.PostMessageW(hwnd, WM_APP_FALLBACK, 0, 0)
    wd = threading.Thread(target=watchdog, daemon=True, name="aum-wv2-watchdog")
    wd.start()

    # ---- 创建环境(异步,回调里 PostMessage 回 UI 线程) ----
    hr = fn(None, user_data or None, None, state.env_handler.ptr)
    if hr != 0:
        log.error("CreateCoreWebView2EnvironmentWithOptions failed "
                  "HRESULT 0x%08X", hr & 0xFFFFFFFF)
        user32.DestroyWindow(hwnd)
        return False

    # ---- 消息循环 ----
    msg = MSG()
    while user32.GetMessageW(byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(byref(msg))
        user32.DispatchMessageW(byref(msg))

    user32.DestroyWindow(hwnd)  # 超时兜底路径下窗口可能仍可见

    ok = bool(state.ready)
    _ACTIVE_STATE = None
    # 清理(尽力而为;进程退出时系统兜底)
    try:
        if state.controller:
            _call(state.controller, 23, ctypes.CFUNCTYPE(c_long, c_void_p))
    except Exception:  # noqa: BLE001
        pass
    log.info("WebView2 window closed (ready=%s)", ok)
    return ok


# ---------------------------------------------------------------------------
# 浏览器 app-mode 兜底
# ---------------------------------------------------------------------------

def _browser_exes() -> list[str]:
    env = os.environ.get("AUM_BROWSER", "").strip()
    out = [env] if env else []
    out += [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        os.path.expandvars(
            r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    seen: set[str] = set()
    return [p for p in out if p and not (p in seen or seen.add(p))]


def _run_app_mode(url: str, title: str) -> int:
    for exe in _browser_exes():
        if not os.path.isfile(exe):
            continue
        profile = os.path.join(
            os.environ.get("LOCALAPPDATA", tempfile.gettempdir()),
            "AIUsageMonitor", "browser-profile")
        try:
            os.makedirs(profile, exist_ok=True)
        except OSError:
            pass
        cmd = [
            exe,
            f"--app={url}",
            "--no-first-run",
            "--no-default-browser-check",
            "--window-size=1280,800",
            f"--user-data-dir={profile}",
        ]
        log.info("launching app-mode window: %s", os.path.basename(exe))
        try:
            proc = subprocess.Popen(cmd)
        except OSError as e:
            log.error("failed to start %s: %s", exe, e)
            continue
        # A browser that exits within the first seconds never showed a
        # usable window (profile lock, missing runtime, ...).  Treat that
        # as a failed attempt and try the next strategy instead of
        # reporting success — the caller must never stop the service for a
        # window that never appeared.
        try:
            time.sleep(2)
            if proc.poll() is not None:
                log.warning("app-mode window exited immediately (rc=%s) — "
                            "trying next strategy", proc.returncode)
                continue
        except KeyboardInterrupt:
            proc.terminate()
            return 1
        log.info("app-mode window started (pid=%d) — waiting for close",
                 proc.pid)
        try:
            proc.wait()
        except KeyboardInterrupt:
            proc.terminate()
        log.info("app-mode window closed")
        return 0
    log.error("no msedge/chrome found for app-mode window")
    return 1


# ---------------------------------------------------------------------------
# 对外入口
# ---------------------------------------------------------------------------

# The currently running window's state (set by open_window, cleared when the
# message loop exits).  The tray integration (desktop_tray.py) drives the
# window through host_control() below from its own threads.
_ACTIVE_STATE: "_State | None" = None

# Set by the launcher: close-to-tray is only honored when a tray icon is
# actually running (--no-tray forces quit-on-close, like the desktop app).
_ALLOW_MINIMIZE_TO_TRAY = False
_START_MINIMIZED = False


def set_minimize_to_tray_allowed(allowed: bool) -> None:
    """Launcher: enable/disable close-to-tray (requires a live tray icon)."""
    global _ALLOW_MINIMIZE_TO_TRAY
    _ALLOW_MINIMIZE_TO_TRAY = bool(allowed)


def set_start_minimized(minimized: bool) -> None:
    """Launcher: start the window hidden (autostart / --minimized)."""
    global _START_MINIMIZED
    _START_MINIMIZED = bool(minimized)


def host_control(action: str, payload: str | None = None) -> bool:
    """Control the open desktop window from any thread (used by the tray).

    actions: toggle | show | hide | navigate(<url>) | quit
    Returns False when no window is currently open.
    """
    state = _ACTIVE_STATE
    if state is None or state.hwnd is None:
        return False
    hwnd = state.hwnd
    if action == "toggle":
        if state.visible:
            user32.PostMessageW(hwnd, WM_APP_HIDE, 0, 0)
        else:
            user32.PostMessageW(hwnd, WM_APP_SHOW, 0, 0)
        return True
    if action == "show":
        user32.PostMessageW(hwnd, WM_APP_SHOW, 0, 0)
        return True
    if action == "hide":
        user32.PostMessageW(hwnd, WM_APP_HIDE, 0, 0)
        return True
    if action == "navigate" and payload:
        with state.lock:
            state.nav_target = payload
        user32.PostMessageW(hwnd, WM_APP_NAV, 0, 0)
        return True
    if action == "quit":
        user32.PostMessageW(hwnd, WM_APP_EXIT, 0, 0)
        return True
    return False


def is_window_visible() -> bool | None:
    """Current visibility of the open window (None when not running)."""
    state = _ACTIVE_STATE
    if state is None:
        return None
    return bool(state.visible)


def open_window(url: str, title: str = "AI Usage Monitor",
                mode: str | None = None) -> int:
    """打开桌面窗口并阻塞到窗口关闭。返回进程退出码。

    ``mode`` overrides ``AUM_DESKTOP_MODE``:
    ``"auto"`` / ``""``  WebView2 → 浏览器 app-mode → 默认浏览器
    ``"webview2"``      只用 WebView2(失败即放弃)
    ``"appmode"``       直接用浏览器 app-mode 窗口
    ``"browser"``       打开默认浏览器并保持服务
    """
    mode = (mode or os.environ.get("AUM_DESKTOP_MODE") or "").strip().lower()
    if mode == "browser":
        log.warning("AUM_DESKTOP_MODE=browser — opening default browser")
        webbrowser.open(url)
        while True:  # 保持服务运行直到进程被结束
            time.sleep(3600)
    if mode == "appmode":
        return _run_app_mode(url, title)
    if mode not in ("", "auto", "webview2"):
        log.warning("unknown AUM_DESKTOP_MODE=%r, using auto", mode)

    ok = _run_webview2(url, title)
    if ok:
        return 0
    if mode == "webview2":
        log.error("forced AUM_DESKTOP_MODE=webview2 failed; giving up")
        return 1
    log.warning("falling back to browser app-mode window")
    rc = _run_app_mode(url, title)
    if rc == 0:
        return 0
    log.warning("app-mode unavailable — opening default browser")
    webbrowser.open(url)
    while True:
        time.sleep(3600)


if __name__ == "__main__":  # 独立自测:python desktop_window.py <url>
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    target = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000/"
    sys.exit(open_window(target, "AI Usage Monitor"))
