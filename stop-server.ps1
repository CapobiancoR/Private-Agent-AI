$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $root 'load-env.ps1')
$pidFile = Join-Path $root 'llama-server.pid'
if (-not (Test-Path -LiteralPath $pidFile)) { throw 'PID file not found; the server may not have been started in the background.' }
$serverPid = [int](Get-Content -LiteralPath $pidFile -Raw).Trim()
$proc = Get-CimInstance Win32_Process -Filter "ProcessId = $serverPid"
if (-not $proc -or $proc.Name -ne 'llama-server.exe') { throw "PID $serverPid does not match llama-server.exe." }
Stop-Process -Id $serverPid -Force
Remove-Item -LiteralPath $pidFile -Force
Write-Host "llama-server terminato (PID $serverPid)."
