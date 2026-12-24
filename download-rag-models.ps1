# Downloads the RAG models once (embeddings and document reading) into the rag-models folder.
# Run it from a normal PowerShell: it needs internet and about 2 GB. Afterwards RAG also works offline.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $root 'load-env.ps1')
$models = Join-Path (Split-Path -Parent $root) 'rag-models'
New-Item -ItemType Directory -Force $models | Out-Null
$env:HF_HOME = $models
$python = Join-Path (Split-Path -Parent $root) 'ragenv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw "RAG environment not found: $python" }
& $python -c "from huggingface_hub import snapshot_download as d; d('intfloat/multilingual-e5-small'); d('sentence-transformers/all-MiniLM-L6-v2'); print('embedding ok')"
& (Join-Path (Split-Path -Parent $python) 'docling-tools.exe') models download -o (Join-Path $models 'docling')
Write-Host "Modelli pronti in $models"
