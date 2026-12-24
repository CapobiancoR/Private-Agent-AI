# Run this script from an elevated PowerShell window to allow the home Wi-Fi subnet.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $root 'load-env.ps1')
$ips = @(Get-NetIPAddress -AddressFamily IPv4 -InterfaceAlias 'Wi-Fi*' -ErrorAction SilentlyContinue | Where-Object {$_.IPAddress -notlike '169.254*' -and $_.IPAddress -ne '127.0.0.1'})
if (-not $ips) { throw 'Could not find a Wi-Fi IPv4 address.' }
$ip = $ips[0].IPAddress
$prefix = [int]$ips[0].PrefixLength
$octets = $ip.Split('.')
$mask = if ($prefix -eq 24) { "$($octets[0]).$($octets[1]).$($octets[2]).0/24" } elseif ($prefix -eq 16) { "$($octets[0]).$($octets[1]).0.0/16" } else { throw "Wi-Fi prefix /$prefix is not handled automatically. Add your LAN range manually." }
$python = if ($env:PA_PYTHON) { $env:PA_PYTHON } else { 'python' }
$existing = Get-NetFirewallRule -DisplayName 'Qwen local chat (LAN)' -ErrorAction SilentlyContinue
if ($existing) { Remove-NetFirewallRule -DisplayName 'Qwen local chat (LAN)' }
New-NetFirewallRule -DisplayName 'Qwen local chat (LAN)' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8090 -LocalAddress $ip -RemoteAddress $mask -Program $python -Profile Any | Out-Null
Write-Host "Firewall rule active: port 8090, only $mask to $ip."
Write-Host "Open http://${ip}:8090 from a device on your home Wi-Fi."
