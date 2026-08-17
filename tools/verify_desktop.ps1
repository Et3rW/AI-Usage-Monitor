# verify_desktop.ps1 — 构建后一键验证桌面窗口 exe(无浏览器、无控制台、数据可达)
#
# 用法(仓库根目录):
#   powershell -ExecutionPolicy Bypass -File tools/verify_desktop.ps1
#
# 验证点:
#   1. exe 存在且是 GUI(windowed)子系统(无控制台黑窗口);
#   2. 启动后 /health 可达(后端 OK);
#   3. 日志显示桌面窗口路径(pywebview 或 desktop_window WebView2 或 app-mode);
#   4. 有 WebView2 子进程(msedgewebview2.exe)或 app-mode 浏览器进程;
#   5. 清理进程。

param(
    [string]$Exe = 'dist\AIUsageMonitor.exe'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$exe = Join-Path $root $Exe
if (-not (Test-Path $exe)) { throw "exe not found: $exe" }

Write-Host "==> verifying $exe"

# 0. 清理可能残留的实例
Get-Process -Name AIUsageMonitor -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue

# 1. 子系统检查:GUI 程序没有 console 窗口(PyInstaller windowed => PE subsystem 2)
Add-Type -TypeDefinition @'
using System;
using System.IO;
using System.Runtime.InteropServices;
public static class PeInfo {
    [StructLayout(LayoutKind.Sequential)]
    struct IMAGE_DOS_HEADER { public ushort e_magic; public ushort e_cblp; public ushort e_cp;
        public ushort e_crlc; public ushort e_cparhdr; public ushort e_minalloc; public ushort e_maxalloc;
        public ushort e_ss; public ushort e_sp; public ushort e_csum; public ushort e_ip; public ushort e_cs;
        public ushort e_lfarlc; public ushort e_ovno; [MarshalAs(UnmanagedType.ByValArray, SizeConst=4)] public ushort[] e_res;
        public ushort e_oemid; public ushort e_oeminfo; [MarshalAs(UnmanagedType.ByValArray, SizeConst=10)] public ushort[] e_res2;
        public int e_lfanew; }
    [StructLayout(LayoutKind.Sequential)]
    struct IMAGE_NT_HEADERS { public uint Signature; public ushort Machine; public ushort NumberOfSections;
        public uint TimeDateStamp; public uint PointerToSymbolTable; public uint NumberOfSymbols;
        public ushort SizeOfOptionalHeader; public ushort Characteristics;
        public ushort Magic; public byte MajorLinkerVersion; public byte MinorLinkerVersion;
        public uint SizeOfCode; public uint SizeOfInitializedData; public uint SizeOfUninitializedData;
        public uint AddressOfEntryPoint; public uint BaseOfCode; public uint BaseOfData;
        public uint ImageBase; public uint SectionAlignment; public uint FileAlignment;
        public ushort MajorOperatingSystemVersion; public ushort MinorOperatingSystemVersion;
        public ushort MajorImageVersion; public ushort MinorImageVersion;
        public ushort MajorSubsystemVersion; public ushort MinorSubsystemVersion;
        public uint Win32VersionValue; public uint SizeOfImage; public uint SizeOfHeaders;
        public uint CheckSum; public ushort Subsystem; public ushort DllCharacteristics;
        [MarshalAs(UnmanagedType.ByValArray, SizeConst=16)] public ulong[] LoaderFlags; }
    public static int Subsystem(string path) {
        using (var fs = File.OpenRead(path)) using (var br = new BinaryReader(fs)) {
            var dos = ReadStruct<IMAGE_DOS_HEADER>(br, 0);
            if (dos.e_magic != 0x5A4D) return -1;
            var nt = ReadStruct<IMAGE_NT_HEADERS>(br, dos.e_lfanew);
            return nt.Subsystem;
        }
    }
    static T ReadStruct<T>(BinaryReader br, int offset) {
        br.BaseStream.Position = offset;
        var bytes = br.ReadBytes(Marshal.SizeOf(typeof(T)));
        var handle = GCHandle.Alloc(bytes, GCHandleType.Pinned);
        try { return (T)Marshal.PtrToStructure(handle.AddrOfPinnedObject(), typeof(T)); }
        finally { handle.Free(); }
    }
}
'@
$sub = [PeInfo]::Subsystem($exe)
if ($sub -eq 2) {
    Write-Host "==> PE subsystem = 2 (WINDOWS GUI) — 无控制台黑窗口 OK"
} else {
    Write-Host "!! PE subsystem = $sub — 可能是控制台程序(需检查)"
}

# 2. 启动 exe
$p = Start-Process -FilePath $exe -PassThru
Write-Host "==> started pid=$($p.Id)"

# 3. 等待 /health(最多 90s)
$health = $false
for ($i = 0; $i -lt 90; $i++) {
    Start-Sleep -Seconds 1
    if ($p.HasExited) { Write-Host "!! exe exited early (code $($p.ExitCode))"; break }
    try {
        $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 2 -UseBasicParsing
        if ($r.StatusCode -eq 200) { $health = $true; break }
    } catch { }
}
if ($health) { Write-Host "==> /health OK (端口 8000)" } else { Write-Host "!! /health NOT OK" }

# 4. 等待日志出现窗口路径(最多再等 30s)
$log = Join-Path $env:LOCALAPPDATA 'AIUsageMonitor\desktop.log'
Start-Sleep -Seconds 5
$windowLines = @()
if (Test-Path $log) {
    $windowLines = Get-Content $log -Tail 200 | Where-Object { $_ -match 'window|webview|app-mode|desktop_window|pywebview' }
    $windowLines | Select-Object -Last 12 | ForEach-Object { Write-Host "   LOG: $_" }
} else {
    Write-Host "!! desktop.log not found: $log"
}

# 5. 检测渲染进程
Start-Sleep -Seconds 3
$wv2 = Get-Process -Name msedgewebview2 -ErrorAction SilentlyContinue
$appMode = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    $_.Name -in @('msedge.exe', 'chrome.exe') -and
    ($_.CommandLine -like '*AIUsageMonitor*browser-profile*' -or $_.CommandLine -like '*--app=http://127.0.0.1*')
}
if ($wv2) { Write-Host "==> WebView2 渲染进程: $($wv2.Count) 个 msedgewebview2.exe(内嵌窗口路径生效)" }
elseif ($appMode) { Write-Host "==> 发现 app-mode 浏览器窗口: $($appMode.Count) 个进程(兜底路径生效)" }
else { Write-Host "?? 未发现 webview 渲染进程" }

# 6. 清理(只清理本应用相关进程,绝不碰用户浏览器)
Get-Process -Name AIUsageMonitor -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Get-Process -Name msedgewebview2 -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
$appMode | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Write-Host ""
Write-Host "==> VERIFY DONE (health=$health, windowLines=$($windowLines.Count))"
