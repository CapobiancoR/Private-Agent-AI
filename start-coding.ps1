# OpenCode server for the app's Coding section: only on 127.0.0.1, with a random password.
# Configuration and sessions live in ..\coding-state, separate from the OpenCode you use by hand.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $root 'load-env.ps1')
$state = Join-Path (Split-Path -Parent $root) 'coding-state'
$projects = Join-Path (Split-Path -Parent $root) 'coding-workspace'
if (Get-NetTCPConnection -LocalPort 4096 -State Listen -ErrorAction SilentlyContinue) { Write-Host 'Coding already running.'; return }
New-Item -ItemType Directory -Force "$state\config\opencode", "$state\data", "$state\cache", $projects | Out-Null
$token = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
Set-Content -LiteralPath "$state\proxy.token" -Value $token -Encoding ascii -NoNewline
(Get-Content -LiteralPath "$root\coding\opencode.jsonc" -Raw -Encoding utf8).Replace('__PROXY_TOKEN__', $token) | Set-Content -LiteralPath "$state\config\opencode\opencode.jsonc" -Encoding utf8NoBOM
try { python -I "$root\projects_index.py" } catch { Write-Host "Project index not updated: $_" }
$bytes = [byte[]]::new(32); [Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
$password = [Convert]::ToHexString($bytes)
Set-Content -LiteralPath "$state\server.pass" -Value $password -Encoding ascii -NoNewline
$opencode = (Get-Command opencode.cmd -ErrorAction Stop).Source
$saved = @{}
$environment = @{ XDG_CONFIG_HOME = "$state\config"; XDG_DATA_HOME = "$state\data"; XDG_STATE_HOME = "$state\data"; XDG_CACHE_HOME = "$state\cache"; OPENCODE_PASSWORD = $password }
foreach ($name in $environment.Keys) { $saved[$name] = [Environment]::GetEnvironmentVariable($name); [Environment]::SetEnvironmentVariable($name, $environment[$name]) }
try {
  $proc = Start-Process -FilePath $opencode -ArgumentList @('serve', '--hostname', '127.0.0.1', '--port', '4096') -WorkingDirectory $projects -PassThru -WindowStyle Hidden -RedirectStandardOutput "$state\server.out.log" -RedirectStandardError "$state\server.err.log"
} finally {
  foreach ($name in $saved.Keys) { [Environment]::SetEnvironmentVariable($name, $saved[$name]) }
}
Set-Content -LiteralPath (Join-Path $root 'coding.pid') -Value $proc.Id -Encoding ascii
$deadline = (Get-Date).AddSeconds(60)
while ((Get-Date) -lt $deadline) {
  if (Get-NetTCPConnection -LocalPort 4096 -State Listen -ErrorAction SilentlyContinue) { Write-Host 'Coding ready.'; return }
  if ($proc.HasExited) { throw "OpenCode exited: see $state\server.err.log" }
  Start-Sleep -Seconds 1
}
throw 'Timeout avviando OpenCode.'
