param([int]$Port = 8090)
$ErrorActionPreference = 'Stop'
. (Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) 'load-env.ps1')

$ips = @(Get-NetIPAddress -AddressFamily IPv4 -InterfaceAlias 'Wi-Fi*' -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notlike '169.254*' -and $_.IPAddress -ne '127.0.0.1' })
if (-not $ips) { $ips = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -like '192.168.*' -and $_.PrefixLength -lt 32 }) }
if (-not $ips) { throw 'Could not find an IPv4 address on the home network.' }
if (-not $tailscale) { throw 'Tailscale is not installed.' }
try { $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port" -TimeoutSec 3 } catch { throw "The web chat is not responding on port $Port. Start the web bridge first." }

$ip = $ips[0].IPAddress
& $tailscale serve --yes --bg "http://${ip}:$Port"
if ($LASTEXITCODE -ne 0) { throw 'Tailscale Serve has not been configured. Enable HTTPS/Serve for this tailnet and run the script again.' }
& $tailscale serve status
