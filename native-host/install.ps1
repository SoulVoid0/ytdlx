# Installs the native helper (ytdlx + yt-dlp) for the "YT Downloader" extension on Windows:
# Firefox / LibreWolf and Chrome / Edge / Brave / Vivaldi / Opera / Chromium.
# Easiest: double-click install.bat (it runs this script).
$ErrorActionPreference = 'Stop'

$HostName   = 'ytdl_helper'
$ExtId      = 'yt-dlp-panel-7f3a9c@local'
$ChromeId   = 'baahphlofedjpcgdiacgnimjjlfmnhgo'   # fixed by the "key" in manifest.chromium.json
$SrcDir     = Split-Path -Parent $MyInvocation.MyCommand.Path
$InstallDir = Join-Path $env:LOCALAPPDATA 'ytdl-helper'
$RootDir    = Split-Path -Parent $SrcDir   # repo / bundle root (has pyproject.toml)

function Say($m)  { Write-Host "==> $m" -ForegroundColor Cyan }
function Warn($m) { Write-Host "!!  $m" -ForegroundColor Yellow }
function Ask($m)  { (Read-Host "$m [y/N]") -match '^[Yy]' }
function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')
}
$HasWinget = [bool](Get-Command winget -ErrorAction SilentlyContinue)

# ------------------------------------------------------------------ python
function Find-Python {
  foreach ($c in @(@('py','-3'), @('python'), @('python3'))) {
    $exe = $c[0]
    if (Get-Command $exe -ErrorAction SilentlyContinue) {
      $args2 = @(); if ($c.Count -gt 1) { $args2 += $c[1] }
      try {
        $p = & $exe @args2 -c "import sys; print(sys.executable if sys.version_info >= (3,10) else '')" 2>$null
        if ($p -and (Test-Path $p) -and ($p -notmatch 'WindowsApps')) { return $p }
      } catch {}
    }
  }
  return $null
}
$Py = Find-Python
if (-not $Py) {
  Warn 'Python 3.10+ was not found.'
  if ($HasWinget -and (Ask 'Install Python 3.12 with winget now?')) {
    winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
    Refresh-Path
    $Py = Find-Python
  }
  if (-not $Py) { Warn 'Install Python from https://www.python.org/downloads/ (tick "Add to PATH"), then run this again.'; Read-Host 'Press Enter to exit'; exit 1 }
}
Say "Using Python: $Py"

# ------------------------------------------------------------------ files + venv
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
Copy-Item (Join-Path $SrcDir 'ytdl_host.py') (Join-Path $InstallDir 'ytdl_host.py') -Force
$VenvPy = Join-Path $InstallDir 'venv\Scripts\python.exe'
if (-not (Test-Path $VenvPy)) {
  Say "Creating virtual environment in $InstallDir\venv"
  & $Py -m venv (Join-Path $InstallDir 'venv')
}
Say 'Installing / updating ytdlx + yt-dlp'
& $VenvPy -m pip install -q --disable-pip-version-check -U pip
& $VenvPy -m pip install -q --disable-pip-version-check -U $RootDir 'yt-dlp[default]'
if ($LASTEXITCODE -ne 0) { Warn 'pip install failed (see above).'; Read-Host 'Press Enter to exit'; exit 1 }

# ytdlx command for terminals: a shim folder on the user PATH (not venv\Scripts, which would shadow python)
$BinDir = Join-Path $InstallDir 'bin'
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
Set-Content -Path (Join-Path $BinDir 'ytdlx.cmd') -Encoding ASCII -Value "@echo off`r`n`"%~dp0..\venv\Scripts\ytdlx.exe`" %*`r`n"
$UserPath = [Environment]::GetEnvironmentVariable('Path','User')
if (-not (($UserPath -split ';') -contains $BinDir)) {
  [Environment]::SetEnvironmentVariable('Path', ($(if ($UserPath) { "$UserPath;" } else { '' }) + $BinDir), 'User')
  Say "Added $BinDir to your PATH (open a new terminal to use 'ytdlx')"
}

$Bat = Join-Path $InstallDir 'ytdl_host.bat'
Set-Content -Path $Bat -Encoding ASCII -Value "@echo off`r`n`"%~dp0venv\Scripts\python.exe`" -u `"%~dp0ytdl_host.py`" %*`r`n"

# ------------------------------------------------------------------ manifest + registry
# Firefox-family and Chromium-family browsers need different manifests (allowed_extensions vs allowed_origins)
$ManifestPath = Join-Path $InstallDir "$HostName.json"
$manifest = [ordered]@{
  name = $HostName
  description = 'yt-dlp helper for the YT Downloader extension'
  path = $Bat
  type = 'stdio'
  allowed_extensions = @($ExtId)
}
[IO.File]::WriteAllText($ManifestPath, ($manifest | ConvertTo-Json))
$ChromeManifestPath = Join-Path $InstallDir "$HostName.chromium.json"
$cmanifest = [ordered]@{
  name = $HostName
  description = 'yt-dlp helper for the YT Downloader extension'
  path = $Bat
  type = 'stdio'
  allowed_origins = @("chrome-extension://$ChromeId/")
}
[IO.File]::WriteAllText($ChromeManifestPath, ($cmanifest | ConvertTo-Json))

$Targets = @(
  @('HKCU:\Software\Mozilla\NativeMessagingHosts', $ManifestPath),
  @('HKCU:\Software\LibreWolf\NativeMessagingHosts', $ManifestPath),
  @('HKCU:\Software\Google\Chrome\NativeMessagingHosts', $ChromeManifestPath),   # also read by Opera
  @('HKCU:\Software\Chromium\NativeMessagingHosts', $ChromeManifestPath),
  @('HKCU:\Software\Microsoft\Edge\NativeMessagingHosts', $ChromeManifestPath),
  @('HKCU:\Software\BraveSoftware\Brave-Browser\NativeMessagingHosts', $ChromeManifestPath),
  @('HKCU:\Software\Vivaldi\NativeMessagingHosts', $ChromeManifestPath)
)
foreach ($t in $Targets) {
  if ($t[0] -match 'LibreWolf' -and -not (Test-Path (Join-Path $env:APPDATA 'librewolf'))) { continue }
  $key = Join-Path $t[0] $HostName
  New-Item -Path $key -Force | Out-Null
  Set-ItemProperty -Path $key -Name '(Default)' -Value $t[1]
  Say "Registered native host in $key"
}

# ------------------------------------------------------------------ ffmpeg + deno
Refresh-Path
if (Get-Command ffmpeg -ErrorAction SilentlyContinue) {
  Say "ffmpeg found: $((Get-Command ffmpeg).Source)"
} else {
  Warn 'ffmpeg not found. It is needed for anything above 360p, MP3 conversion, and embedding thumbnails.'
  if ($HasWinget -and (Ask 'Install ffmpeg with winget now?')) {
    winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
  } elseif (-not $HasWinget) { Warn 'Download ffmpeg from https://www.gyan.dev/ffmpeg/builds/ and add its bin folder to PATH (or set the path in the extension options).' }
}
if ((Get-Command deno -ErrorAction SilentlyContinue) -or (Get-Command node -ErrorAction SilentlyContinue)) {
  Say 'JavaScript runtime found.'
} else {
  Warn 'No JavaScript runtime found. yt-dlp needs one (Deno recommended) to unlock all YouTube formats.'
  if ($HasWinget -and (Ask 'Install Deno with winget now?')) {
    winget install -e --id DenoLand.Deno --accept-package-agreements --accept-source-agreements
  } elseif (-not $HasWinget) { Warn 'Install Deno: irm https://deno.land/install.ps1 | iex' }
}

# ------------------------------------------------------------------ self-test
Refresh-Path
Say 'Self-test:'
$test = @'
import json, struct, subprocess, sys
p = subprocess.Popen([sys.executable, sys.argv[1]], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
d = json.dumps({"cmd": "ping"}).encode()
out, _ = p.communicate(struct.pack("<I", len(d)) + d, timeout=60)
r = json.loads(out[4:])
print("   ytdlx      :", r.get("ytdlx"))
print("   yt-dlp     :", r.get("ytdlp"))
print("   ffmpeg     :", r.get("ffmpeg") or "NOT FOUND (open a new window / reboot if just installed)")
print("   JS runtime :", ", ".join(r.get("jsRuntimes") or []) or "NOT FOUND")
print("   saves to   :", r.get("downloadDir"))
'@
$tmp = Join-Path $env:TEMP 'ytdl_selftest.py'
[IO.File]::WriteAllText($tmp, $test)
& $VenvPy $tmp (Join-Path $InstallDir 'ytdl_host.py')
Remove-Item $tmp -ErrorAction SilentlyContinue
Say 'Done. Fully quit and restart your browser so it picks up the helper.'
Read-Host 'Press Enter to close'
