# Trascrizione e sintesi vocale locali (CPU), solo su 127.0.0.1:8091.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $root 'load-env.ps1')
$python = if ($env:PA_VOICE_PYTHON) { $env:PA_VOICE_PYTHON } else { Join-Path (Split-Path -Parent $root) 'voicevenv\Scripts\python.exe' }
if (Get-NetTCPConnection -LocalPort 8091 -State Listen -ErrorAction SilentlyContinue) { Write-Host 'Voice already running.'; return }
$proc = Start-Process -FilePath $python -ArgumentList @('-X', 'utf8', (Join-Path $root 'voice_service.py')) -WorkingDirectory $root -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $root 'voice.out.log') -RedirectStandardError (Join-Path $root 'voice.err.log')
Set-Content -LiteralPath (Join-Path $root 'voice.pid') -Value $proc.Id -Encoding ascii
$deadline = (Get-Date).AddMinutes(10)
while ((Get-Date) -lt $deadline) {
  if ($proc.HasExited) { throw 'Il servizio voce e'' terminato: vedi voice.err.log' }
  try { Invoke-RestMethod -Uri 'http://127.0.0.1:8091' -TimeoutSec 2 | Out-Null; Write-Host 'Voice ready.'; return } catch { Start-Sleep -Seconds 2 }
}
throw 'Timeout while starting the voice service.'
