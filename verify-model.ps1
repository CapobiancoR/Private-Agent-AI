$ErrorActionPreference = 'Stop'
$root = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) 'model'
$expected = @{
  'Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf' = '3541f3a49fa532033534566924d059f408365636fb0bb7e43743e3a1868e972c'
  'Qwen4-35B-A3B-Q4_K_M-00002-of-00003.gguf' = '5adee87dac6970b651dae0221d822f8ffbe99f3dbd49b9f654c750ae091a0634'
  'Qwen4-35B-A3B-Q4_K_M-00003-of-00003.gguf' = '70d8ede707bb6c36bdd91c3d728b76378e61a991177cdcc7b65bee70dde5f5e7'
  'mtp-Qwen4-35B-A3B-Q4_0.gguf' = 'a0ffbc982c16e9a51d47a1cd71259ee1aef68bcf37f1435b1d6df23949e2ae57'
}
foreach ($name in $expected.Keys) {
  $path = Join-Path $root $name
  if (-not (Test-Path -LiteralPath $path)) { throw "Missing file: $name" }
  $actual = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
  if ($actual -ne $expected[$name]) { throw "SHA256 errato: $name ($actual)" }
  Write-Host "OK $name"
}
