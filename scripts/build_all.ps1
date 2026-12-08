# Rebuild every offline artifact: synth -> linkage -> features -> model -> evaluation -> evidence.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location (Join-Path $Root "backend")
$Vpy = Join-Path $Root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $Vpy)) { Write-Host "Run scripts\dev.ps1 once first to create backend\.venv"; exit 1 }
& $Vpy -m pip install -q -r requirements-pipeline.txt
& $Vpy -m poshan.pipeline.build_all @args
