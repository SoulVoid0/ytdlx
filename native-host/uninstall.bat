@echo off
for %%K in ("Mozilla" "LibreWolf" "Google\Chrome" "Chromium" "Microsoft\Edge" "BraveSoftware\Brave-Browser" "Vivaldi") do reg delete "HKCU\Software\%%~K\NativeMessagingHosts\ytdl_helper" /f >nul 2>&1
powershell -NoProfile -Command "$b = Join-Path $env:LOCALAPPDATA 'ytdl-helper\bin'; $p = [Environment]::GetEnvironmentVariable('Path','User'); if ($p) { [Environment]::SetEnvironmentVariable('Path', ((($p -split ';') | Where-Object { $_ -and $_ -ne $b }) -join ';'), 'User') }"
rmdir /s /q "%LOCALAPPDATA%\ytdl-helper"
echo Native helper removed.
pause
