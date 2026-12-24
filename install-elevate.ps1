# Installs the elevation broker as a task that starts at boot with the highest privileges.
# Run it YOURSELF, once, from PowerShell as administrator (you accept the UAC prompt). It does not start by itself and bypasses nothing.
# Usage: .\install-elevate.ps1            install/update and show the phone pairing code (only once)
#      .\install-elevate.ps1 -Remove    toglie tutto
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole('Administrators')) { throw 'Open PowerShell as administrator.' }
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $root 'load-env.ps1')
$name = 'PrivateAgent-Elevate'
$data = Join-Path $env:ProgramData 'PrivateAgent'
if ($Remove) { Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue; Write-Host 'Rimosso.'; return }
New-Item -ItemType Directory -Force $data | Out-Null
# Folder readable and writable only by Administrators and SYSTEM: the secret's hash and the log live here.
icacls $data /inheritance:r /grant:r '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-18:(OI)(CI)F' | Out-Null
$python = (Get-Command python -ErrorAction Stop).Source
$action = New-ScheduledTaskAction -Execute $python -Argument "-I `"$root\elevate_service.py`"" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn
$principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -RunLevel Highest
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $principal -Force | Out-Null
Write-Host "Phone code (enter it in the app, it will not be shown again):"
python -I "$root\elevate_service.py" pair
Start-ScheduledTask -TaskName $name
Write-Host 'Servizio avviato. Log: ' (Join-Path $data 'elevation.log')
