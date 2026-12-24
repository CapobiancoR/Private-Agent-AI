$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $root 'load-env.ps1')
$pidFile = Join-Path $root 'web-bridge.pid'
if (-not (Test-Path -LiteralPath $pidFile)) { throw 'PID file not found; the web chat may already be off.' }
$webPid = [int](Get-Content -LiteralPath $pidFile -Raw).Trim()
$proc = Get-CimInstance Win32_Process -Filter "ProcessId = $webPid"
if (-not $proc -or $proc.Name -ne 'python.exe' -or $proc.CommandLine -notlike '*web-bridge.py*') { throw "PID $webPid does not match the Qwen web bridge." }
Stop-Process -Id $webPid -Force
Remove-Item -LiteralPath $pidFile -Force
Write-Host "Chat web terminata (PID $webPid)."
$tailPidFile = Join-Path $root 'web-bridge-tailnet.pid'
if (Test-Path -LiteralPath $tailPidFile) {
  $tailPid = [int](Get-Content -LiteralPath $tailPidFile -Raw).Trim()
  $tail = Get-CimInstance Win32_Process -Filter "ProcessId = $tailPid"
  if ($tail -and $tail.Name -eq 'python.exe' -and $tail.CommandLine -like '*web-bridge.py*') { Stop-Process -Id $tailPid -Force; Write-Host "Accesso Tailscale terminato (PID $tailPid)." }
  Remove-Item -LiteralPath $tailPidFile -Force
}
$voicePidFile = Join-Path $root 'voice.pid'
if (Test-Path -LiteralPath $voicePidFile) {
  $voicePid = [int](Get-Content -LiteralPath $voicePidFile -Raw).Trim()
  $voice = Get-CimInstance Win32_Process -Filter "ProcessId = $voicePid"
  if ($voice -and $voice.CommandLine -like '*voice_service.py*') { Stop-Process -Id $voicePid -Force; Write-Host "Servizio voce terminato (PID $voicePid)." }
  Remove-Item -LiteralPath $voicePidFile -Force
}
