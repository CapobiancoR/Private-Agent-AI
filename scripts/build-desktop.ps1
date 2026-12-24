# Compila e installa l'app desktop Private Agent su Windows: icona sul desktop e nel menu Start.
# Uso (PowerShell):  .\scripts\build-desktop.ps1 [-Autostart]
param([switch]$Autostart)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

function Need($command, $wingetId, $label) {
  if (Get-Command $command -ErrorAction SilentlyContinue) { return }
  Write-Host "== Installo $label =="
  winget install --id $wingetId -e --silent --accept-package-agreements --accept-source-agreements
  $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
  if (-not (Get-Command $command -ErrorAction SilentlyContinue)) { throw "$label installato: chiudi e riapri PowerShell, poi rilancia lo script." }
}
Need 'node' 'OpenJS.NodeJS.LTS' 'Node.js'
if (-not (Get-Command python -ErrorAction SilentlyContinue) -and -not (Get-Command py -ErrorAction SilentlyContinue)) { Need 'python' 'Python.Python.3.12' 'Python 3.12' }

Write-Host '== Interfaccia (stesso codice dell''app mobile) =='
Push-Location "$root\ios-client"; npm ci; if ($LASTEXITCODE) { throw 'npm ci (ios-client) fallito' }; Pop-Location
Push-Location "$root\desktop"
npm ci; if ($LASTEXITCODE) { throw 'npm ci (desktop) fallito' }
npm run ui; if ($LASTEXITCODE) { throw 'build interfaccia fallita' }
Write-Host '== Installer Windows =='
npm run dist:win; if ($LASTEXITCODE) { throw 'build installer fallita' }
Pop-Location

$installer = Get-ChildItem "$root\desktop\release\*.exe" | Where-Object { $_.Name -notlike '*uninstall*' } | Sort-Object LastWriteTime -Descending | Select-Object -First 1
Write-Host "Installo $($installer.Name) (icona sul desktop e nel menu Start)"
Start-Process -FilePath $installer.FullName -ArgumentList '/S' -Wait
$app = Get-ChildItem "$env:LOCALAPPDATA\Programs" -Recurse -Filter 'Private Agent.exe' -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
if ($Autostart -and (Test-Path $app)) {
  Set-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'PrivateAgent' -Value "`"$app`""
  Write-Host 'Si aprira'' da solo a ogni accesso.'
}
if (Test-Path $app) { Start-Process $app }
Write-Host 'Fatto. Server, chat e modello partono da soli aprendo l''icona Private Agent.'
