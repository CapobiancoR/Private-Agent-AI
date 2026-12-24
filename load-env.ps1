# Loads `.env.local` (untracked) and finds the computer's tools. Every script includes it with: . (Join-Path $root 'load-env.ps1')
$envFile = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) '.env.local'
if (Test-Path -LiteralPath $envFile) {
  foreach ($line in Get-Content -LiteralPath $envFile) {
    if ($line -match '^\s*([A-Za-z0-9_]+)\s*=\s*(.*?)\s*$' -and -not $line.TrimStart().StartsWith('#')) {
      if (-not [Environment]::GetEnvironmentVariable($Matches[1])) { [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2].Trim('"', "'")) }
    }
  }
}
$parent = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$tailscale = (Get-Command tailscale -ErrorAction SilentlyContinue).Source
if (-not $tailscale -and (Test-Path 'C:\Program Files\Tailscale\tailscale.exe')) { $tailscale = 'C:\Program Files\Tailscale\tailscale.exe' }
