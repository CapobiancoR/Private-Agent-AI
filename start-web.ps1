param([int]$Port = 8090)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $root 'load-env.ps1')
$python = if ($env:PA_PYTHON) { $env:PA_PYTHON } else { 'python' }
$ragPython = Join-Path (Split-Path -Parent $root) 'ragenv\Scripts\python.exe'  # Docling and txtai (RAG) live here
if (Test-Path -LiteralPath $ragPython) { $python = $ragPython }
$ips = @(Get-NetIPAddress -AddressFamily IPv4 -InterfaceAlias 'Wi-Fi*' -ErrorAction SilentlyContinue | Where-Object {$_.IPAddress -notlike '169.254*' -and $_.IPAddress -ne '127.0.0.1'})
if (-not $ips) { $ips = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object {$_.IPAddress -like '192.168.*' -and $_.PrefixLength -lt 32}) }
if (-not $ips) { throw 'Could not find a Wi-Fi IPv4 address. Connect the PC to the home network and try again.' }
$ip = $ips[0].IPAddress
try { $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8080/health' -TimeoutSec 3 } catch { throw 'The model is not responding on 127.0.0.1:8080. Start llama-server first.' }
$pidFile = Join-Path $root 'web-bridge.pid'
if (Test-Path -LiteralPath $pidFile) {
  $oldPid = [int](Get-Content -LiteralPath $pidFile -Raw).Trim()
  if (Get-Process -Id $oldPid -ErrorAction SilentlyContinue) { throw "The web chat seems to be already running (PID $oldPid)." }
  Remove-Item -LiteralPath $pidFile -Force
}
$outLog = Join-Path $root 'web-bridge.out.log'; $errLog = Join-Path $root 'web-bridge.err.log'
$proc = Start-Process -FilePath $python -ArgumentList @((Join-Path $root 'web-bridge.py'), $ip) -WorkingDirectory $root -PassThru -WindowStyle Hidden -RedirectStandardOutput $outLog -RedirectStandardError $errLog
Set-Content -LiteralPath $pidFile -Value $proc.Id -Encoding ascii
Start-Sleep -Seconds 1
if ($proc.HasExited) { Remove-Item -LiteralPath $pidFile -Force; throw "The web bridge did not start. Log: $errLog" }
& (Join-Path $root 'start-voice.ps1')
& (Join-Path $root 'start-tailnet.ps1')
Write-Host "Chat ready: http://${ip}:8090"
Write-Host "From a phone or tablet: join the same Wi-Fi and open the address above."
Write-Host "Arresto: powershell -ExecutionPolicy Bypass -File `"$root\stop-web.ps1`""
