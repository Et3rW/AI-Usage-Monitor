# build_exe.ps1 — 把后端 + Pi 前端打包成单个 AIUsageMonitor.exe
#
# 用法(在仓库根目录):
#   powershell -ExecutionPolicy Bypass -File tools/build_exe.ps1
#   powershell -ExecutionPolicy Bypass -File tools/build_exe.ps1 -RefreshWeb   # 重新从前端 dist 同步 web/
#
# 产物: dist\AIUsageMonitor.exe
#
# 说明:
# * 前端产物默认取 <repo>\web\(已提交;由 aum-fe-pi 的 dist 复制而来,
#   且 API 请求已改为同源相对路径)。加 -RefreshWeb 会从
#   ..\aum-fe-pi\dist 重新复制并打同源补丁。
# * PyInstaller 6.22 与 hooks-contrib 以 wheel 形式离线存放在
#   tools\pyi-wheels\(本机无外网时也能构建);构建时解压到 build\pyi-vendor
#   并加入 PYTHONPATH,无需 pip install。有外网的机器可直接
#   `pip install pyinstaller pyinstaller-hooks-contrib`。

param(
    [switch]$RefreshWeb,
    [switch]$SkipClean
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "==> AI Usage Monitor single-exe build"
Write-Host "    root: $root"

# ---------- 1. 同步前端产物到 web/ ----------
if ($RefreshWeb) {
    $dist = Join-Path (Split-Path -Parent $root) 'aum-fe-pi\dist'
    if (-not (Test-Path (Join-Path $dist 'index.html'))) {
        throw "frontend dist not found: $dist (run the Pi frontend build first)"
    }
    Write-Host "==> syncing frontend: $dist -> web/"
    Remove-Item -Recurse -Force web -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force web | Out-Null
    Copy-Item -Recurse -Force (Join-Path $dist '*') web\
    # 同源补丁:把构建产物里写死的 API 基址(http://127.0.0.1:8000)
    # 改成相对路径(仅改请求基址常量,保留侧边栏地址展示)。
    $js = Get-ChildItem web\assets -Filter 'index-*.js' | Select-Object -First 1
    if ($js) {
        $raw = [System.IO.File]::ReadAllText($js.FullName)
        # 兼容任意 minify 变量名:形如  X=`http://127.0.0.1:8000` 的模板字符串。
        $pat = '\b([A-Za-z_$][\w$]*)={`http://127\.0\.0\.1:8000`}'
        if ($raw -match $pat) {
            $new = [regex]::Replace($raw, $pat, '$1=``')
            [System.IO.File]::WriteAllText($js.FullName, $new)
            Write-Host "==> patched relative API base in $($js.Name)"
        } elseif ($raw.Contains('http://127.0.0.1:8000')) {
            throw "absolute API base found in $($js.Name) but template-literal form does not match — fix the patch pattern"
        } else {
            Write-Host '==> no absolute API base found in bundle (already relative?)'
        }
    }
} else {
    if (-not (Test-Path 'web\index.html')) {
        throw "web\ missing — run with -RefreshWeb or restore web\ from version control"
    }
    Write-Host "==> web\ already present (use -RefreshWeb to re-sync from the frontend dist)"
}

# ---------- 2. 离线解压 PyInstaller 依赖 ----------
$vendor = Join-Path $root 'build\pyi-vendor'
if (-not (Test-Path $vendor)) {
    Write-Host "==> extracting vendored PyInstaller wheels -> build\pyi-vendor"
    New-Item -ItemType Directory -Force $vendor | Out-Null
    Get-ChildItem tools\pyi-wheels\*.whl | ForEach-Object {
        python -m zipfile -e $_.FullName $vendor
        if ($LASTEXITCODE -ne 0) { throw "failed to extract $($_.Name)" }
    }
} else {
    Write-Host "==> build\pyi-vendor already extracted"
}

# ---------- 3. 构建 ----------
# PYTHONPATH: build\gui-vendor 提供桌面窗口依赖(pywebview/pythonnet/
# clr_loader/proxy_tools/bottle,离线 vendored),build\pyi-vendor 提供
# PyInstaller 本体与 hooks。
$guiVendor = Join-Path $root 'build\gui-vendor'
$vendor = Join-Path $root 'build\pyi-vendor'
$env:PYTHONPATH = "$guiVendor;$vendor;$env:PYTHONPATH"
Write-Host "==> running PyInstaller (onefile)"
if (-not $SkipClean) {
    Remove-Item -Recurse -Force -Path build\pyi, build\AIUsageMonitor -ErrorAction SilentlyContinue
    Remove-Item -Force dist\AIUsageMonitor.exe -ErrorAction SilentlyContinue
}
python -m PyInstaller --noconfirm --clean --distpath dist --workpath build\pyi AIUsageMonitor.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed (exit $LASTEXITCODE)" }

$exe = Join-Path $root 'dist\AIUsageMonitor.exe'
if (-not (Test-Path $exe)) { throw "expected exe not found: $exe" }
$size = (Get-Item $exe).Length
Write-Host ""
Write-Host "==> BUILD OK: $exe ($([math]::Round($size/1MB, 1)) MB)"
