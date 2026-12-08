# One-command local run (Windows PowerShell): venv + deps (if missing) -> API + Vite dev server.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Find-Python312 {
    try { $v = & py -3.12 --version 2>$null; if ($LASTEXITCODE -eq 0) { return @("py", "-3.12") } } catch {}
    try {
        $envs = & conda env list --json 2>$null | ConvertFrom-Json
        foreach ($e in $envs.envs) {
            $exe = Join-Path $e "python.exe"
            if (Test-Path $exe) { $ver = & $exe -c "import sys;print('%d.%d' % sys.version_info[:2])"; if ($ver -eq "3.12") { return @($exe) } }
        }
        & conda create -y -n poshan312 python=3.12 | Out-Null
        $base = (& conda info --base).Trim()
        return @((Join-Path $base "envs\poshan312\python.exe"))
    } catch {}
    return $null
}

$Vpy = Join-Path $Root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $Vpy)) {
    $py = Find-Python312
    if ($null -eq $py) { Write-Host "Python 3.12 not found. Install it or run: conda create -y -n poshan312 python=3.12"; exit 1 }
    Write-Host "Creating backend\.venv with $($py -join ' ')"
    if ($py.Count -gt 1) { & $py[0] $py[1] -m venv backend\.venv } else { & $py[0] -m venv backend\.venv }
}

$Stamp = Join-Path $Root "backend\.venv\.req-stamp"
$Req = Join-Path $Root "backend\requirements.txt"
if (-not (Test-Path $Stamp) -or ((Get-Item $Req).LastWriteTime -gt (Get-Item $Stamp).LastWriteTime)) {
    & $Vpy -m pip install -q --upgrade pip
    & $Vpy -m pip install -q -r $Req
    New-Item -ItemType File -Force $Stamp | Out-Null
}

try { $nodeVer = & node -v } catch { Write-Host "Node 20+ is required: winget install OpenJS.NodeJS.LTS"; exit 1 }
if (-not (Test-Path (Join-Path $Root "frontend\node_modules"))) { Push-Location frontend; npm install --no-audit --no-fund; Pop-Location }

$api = Start-Process -FilePath $Vpy -ArgumentList "-m","uvicorn","poshan.api.main:app","--host","127.0.0.1","--port","8000" -WorkingDirectory (Join-Path $Root "backend") -PassThru -NoNewWindow
Write-Host ""
Write-Host "  API      http://127.0.0.1:8000   (OpenAPI: /docs)"
Write-Host "  Web app  http://localhost:5173"
Write-Host "  Demo login: pick a role, PIN 1234 (synthetic data only)"
Write-Host ""
try {
    Push-Location frontend
    npm run dev
} finally {
    Pop-Location
    if ($api -and -not $api.HasExited) { Stop-Process -Id $api.Id -Force }
}
