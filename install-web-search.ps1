$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $root 'load-env.ps1')
$python = if ($env:PA_PYTHON) { $env:PA_PYTHON } else { 'python' }
$target = Join-Path $root 'web-deps'
& $python -m pip install --disable-pip-version-check --upgrade --target $target -r (Join-Path $root 'requirements-web.txt')
if ($LASTEXITCODE -ne 0) { throw 'Search engine installation failed.' }
Write-Host 'Libreria web search installata.'
