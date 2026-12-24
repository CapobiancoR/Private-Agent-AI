# Exposes the chat only on the private Tailscale network (encrypted traffic, only your devices). Used by the iOS app.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $root 'load-env.ps1')
try { & (Join-Path $root 'start-coding.ps1') } catch { Write-Warning "Coding not started: $_" }
$python = if ($env:PA_PYTHON) { $env:PA_PYTHON } else { 'python' }
$ragPython = Join-Path (Split-Path -Parent $root) 'ragenv\Scripts\python.exe'  # Docling and txtai (RAG) live here
if (Test-Path -LiteralPath $ragPython) { $python = $ragPython }
$ip = (& $tailscale ip -4 | Select-Object -First 1)
if (-not $ip) { throw 'Tailscale is not connected.' }
$pidFile = Join-Path $root 'web-bridge-tailnet.pid'
if (Test-Path -LiteralPath $pidFile) {
  $oldPid = [int](Get-Content -LiteralPath $pidFile -Raw).Trim()
  if (Get-Process -Id $oldPid -ErrorAction SilentlyContinue) { Write-Host "Tailscale access already running (PID $oldPid)."; return }
  Remove-Item -LiteralPath $pidFile -Force
}
$proc = Start-Process -FilePath $python -ArgumentList @((Join-Path $root 'web-bridge.py'), $ip) -WorkingDirectory $root -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $root 'web-bridge-tailnet.out.log') -RedirectStandardError (Join-Path $root 'web-bridge-tailnet.err.log')
Set-Content -LiteralPath $pidFile -Value $proc.Id -Encoding ascii
Start-Sleep -Seconds 1
if ($proc.HasExited) { Remove-Item -LiteralPath $pidFile -Force; throw 'Tailscale access did not start: see web-bridge-tailnet.err.log' }
Write-Host "Tailscale access running: http://${ip}:8090"
