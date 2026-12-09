# Khởi chạy 1 chạm: dev_live_server (8000) + Vite (5200) + in tài khoản thử.
# Dùng: powershell -ExecutionPolicy Bypass -File scripts\start_vita_local.ps1 [-Reset] [-ApiPort 8000] [-WebPort 5200]
param([switch]$Reset, [int]$ApiPort = 8000, [int]$WebPort = 5200)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Test-PortFree([int]$p) { -not (Get-NetTCPConnection -State Listen -LocalPort $p -ErrorAction SilentlyContinue) }
foreach ($p in @($ApiPort, $WebPort)) {
  if (-not (Test-PortFree $p)) { throw "Cổng $p đang bận. Dừng tiến trình cũ hoặc chọn cổng khác (-ApiPort / -WebPort)." }
}

$py = if (Test-Path "$root\.venv\Scripts\python.exe") { "$root\.venv\Scripts\python.exe" } else { 'python' }
if ($Reset -or -not (Test-Path "$root\.local\vita_dev.sqlite")) {
  Write-Host 'Seed dữ liệu (DB rỗng hoặc -Reset)...'
  & $py scripts\dev_live_server.py --port $ApiPort --reset --seed
}

Start-Process -FilePath $py -ArgumentList @('scripts\dev_live_server.py', '--port', $ApiPort) -WorkingDirectory $root -WindowStyle Minimized
$env:VITE_API_TARGET = "http://127.0.0.1:$ApiPort"
Start-Process -FilePath 'npx.cmd' -ArgumentList @('vite', '--port', $WebPort) -WorkingDirectory "$root\frontend" -WindowStyle Minimized

Write-Host "`nVita local: http://127.0.0.1:$WebPort/vita/   (API: http://127.0.0.1:$ApiPort)"
Write-Host 'Tài khoản thử (.local/dev_users.json, không commit):'
(Get-Content "$root\.local\dev_users.json" -Raw -Encoding UTF8 | ConvertFrom-Json).users |
  ForEach-Object { '  {0,-24} {1,-22} {2}' -f $_.user, $_.designation, $_.password }
