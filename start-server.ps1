param(
  [int]$CacheMiB = 8192,
  [int]$Context = 131072,
  [int]$Port = 8080,
  [switch]$Mtp,
  [switch]$Background
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $root 'load-env.ps1')
if ($env:PA_CONTEXT -and -not $PSBoundParameters.ContainsKey('Context')) { $Context = [int]$env:PA_CONTEXT }
$server = if ($env:PA_LLAMA_SERVER) { $env:PA_LLAMA_SERVER } else { Join-Path (Split-Path -Parent $root) 'runtime\llama-server.exe' }
$profile = if ($env:PA_PROFILE) { $env:PA_PROFILE } else { 'moe' }   # moe = Qwen4-35B-A3B, small = Qwen3.5-9B
$model = if ($env:PA_MODEL) { $env:PA_MODEL } else { Join-Path $root 'model\Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf' }
if (-not (Test-Path -LiteralPath $model)) { throw "Model not found: $model" }
if ($profile -eq 'small') {
  $serverArgs = @('-m', $model, '-ngl', '99', '--ctx-size', "$Context", '--flash-attn', 'on', '--cache-type-k', 'q8_0', '--cache-type-v', 'q8_0',
    '--no-webui', '--parallel', '1', '--host', '127.0.0.1', '--port', "$Port")
} else {
$serverArgs = @(
  '-m', $model,
  '-ngl', 'all',
  '--cpu-moe',
  '--moe-cache-mib', "$CacheMiB",
  '--moe-cache-cpu-share', '0',
  '--load-mode', 'none',
  '--lazy-mode', 'off',
  '--threads', '12',
  '--threads-batch', '12',
  '--ctx-size', "$Context",
  '--flash-attn', 'on',
  '--cache-type-k', 'q8_0',
  '--cache-type-v', 'q8_0',
  '--fit', 'on',
  '--fit-target', '1024',
  '--no-webui',
  '--parallel', '1',
  '--cache-ram', '12288',
  '--host', '127.0.0.1',
  '--port', "$Port"
)
}
if ($Mtp -and $profile -ne 'small') {
  $draft = if ($env:PA_DRAFT_MODEL) { $env:PA_DRAFT_MODEL } else { Join-Path $root 'model\mtp-Qwen4-35B-A3B-Q4_0.gguf' }
  if (-not (Test-Path -LiteralPath $draft)) { throw "MTP sidecar not found: $draft" }
  $serverArgs += @('--spec-type', 'draft-mtp', '--spec-draft-model', $draft, '--spec-draft-ngl', 'all', '--spec-draft-n-max', '4')
}
$mode = if ($Mtp) { ' + MTP Q4_0' } else { '' }
if ($Background) {
  try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 2
    if ($health.status -eq 'ok') { throw "A server is already running on port $Port." }
  } catch {
    if ($_.Exception.Message -like 'A server is already running*') { throw }
  }
  $outLog = Join-Path $root 'llama-server.out.log'
  $errLog = Join-Path $root 'llama-server.err.log'
  $pidFile = Join-Path $root 'llama-server.pid'
  $proc = Start-Process -FilePath $server -ArgumentList $serverArgs -WorkingDirectory (Split-Path -Parent $server) -PassThru -WindowStyle Hidden -RedirectStandardOutput $outLog -RedirectStandardError $errLog
  Set-Content -LiteralPath $pidFile -Value $proc.Id -Encoding ascii
  Write-Host "Model started (PID $($proc.Id)); waiting for it to load..."
  $deadline = (Get-Date).AddMinutes(15)
  while ((Get-Date) -lt $deadline) {
    if ($proc.HasExited) { throw "llama-server exited (code $($proc.ExitCode)); check $errLog" }
    try {
      $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 3
      if ($health.status -eq 'ok') { Write-Host "Ready: http://127.0.0.1:$Port/v1 | cache $CacheMiB MiB | CPU share 0$mode"; exit 0 }
    } catch { }
    Start-Sleep -Seconds 2
  }
  throw "Timeout while loading the model. Log: $errLog"
}
Write-Host "Qwen4-35B-A3B Q4_K_M | cache MoE $CacheMiB MiB | CPU share 0 | ctx $Context$mode"
& $server @serverArgs
exit $LASTEXITCODE




