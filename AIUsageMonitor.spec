# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the single-file DESKTOP app AIUsageMonitor.exe.
#
# Bundles the REST API backend (api/ + usage_monitor/) and the Pi frontend
# (web/) into ONE *windowed* executable.  The frontend is shown in a native
# desktop window (pywebview -> Edge WebView2 via pythonnet): no console
# window, no browser tab.
#
# Build offline from the vendored wheels (PyInstaller itself) plus the
# vendored GUI packages (build/gui-vendor: pywebview/pythonnet/clr_loader…):
#
#   powershell -ExecutionPolicy Bypass -File tools/build_exe.ps1
#
# or manually (requires pyinstaller + pyinstaller-hooks-contrib importable
# and the GUI vendor dir on PYTHONPATH):
#
#   python -m PyInstaller --noconfirm --clean --distpath dist \
#       --workpath build/pyi AIUsageMonitor.spec

datas = [("web", "web")]

# pythonnet 3.x ships its .NET runtime (pythonnet/runtime/*.dll) and a
# PyInstaller hook of its own (entry point "pyinstaller40").  Collect the
# whole package explicitly so the bundled runtime is complete regardless of
# hook-loading order between hooks-contrib and the package hook.
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

pythonnet_datas = collect_data_files("pythonnet")
pythonnet_binaries = collect_dynamic_libs("pythonnet")
datas += pythonnet_datas
binaries = pythonnet_binaries

hiddenimports = [
    # uvicorn selects loops/protocols dynamically; hook-uvicorn from
    # pyinstaller-hooks-contrib usually covers this, list explicitly as
    # cheap insurance against future hook changes.
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    # Restored desktop-feature modules (tray integration, credential store,
    # account API router) — imported lazily at runtime, listed explicitly.
    "desktop_tray",
    "usage_monitor.credentials",
    "api.routers.accounts",
    # pywebview desktop shell (Windows backend: EdgeChromium/WebView2).
    # hook-webview (data: webview/lib/* incl. WebView2Loader.dll) and
    # hook-clr / hook-clr_loader (pythonnet: clr.pyd + Python.Runtime.dll
    # + the .NET host loader) come from pyinstaller-hooks-contrib.
    "webview",
    "webview.platforms",
    "webview.platforms.edgechromium",
    "webview.platforms.winforms",
    "clr",
    "clr_loader",
    "proxy_tools",
    "bottle",
]

a = Analysis(
    ["launcher.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "unittest",
        "pytest",
        "pydoc",
        "numpy",
        "pandas",
        "torch",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="AIUsageMonitor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=True,
    icon="tools/icon.ico",
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
