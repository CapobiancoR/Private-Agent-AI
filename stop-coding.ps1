# Stops only the Coding server started by start-coding.ps1.
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $root 'load-env.ps1')
$pidFile = Join-Path $root 'coding.pid'
if (-not (Test-Path -LiteralPath $pidFile)) { Write-Host 'Coding is not running.'; return }
$id = [int](Get-Content -LiteralPath $pidFile -Raw).Trim()
$proc = Get-CimInstance Win32_Process -Filter "ProcessId = $id"
if ($proc -and $proc.CommandLine -like '*opencode*serve*') { taskkill /PID $id /T /F | Out-Null }
Remove-Item -LiteralPath $pidFile -Force
Write-Host 'Coding fermato.'
