$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $ProjectRoot 'backend'
$Python = Join-Path $Backend '.venv\Scripts\python.exe'
$Requirements = Join-Path $Backend 'requirements-ml.txt'

if (!(Test-Path $Python)) {
    throw "Project virtual environment not found. Run .\scripts\setup-local.ps1 first."
}
if (!(Test-Path $Requirements)) {
    throw "Advanced ML requirements file is missing: $Requirements"
}

Write-Host 'Installing the optional advanced FinSight AI/ML stack.' -ForegroundColor Cyan
Write-Host 'This is a large install. It does not download FinBERT or embedding model weights yet.' -ForegroundColor Yellow
& $Python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw 'Could not upgrade pip.' }
& $Python -m pip install --no-cache-dir -r $Requirements
if ($LASTEXITCODE -ne 0) { throw 'Advanced ML dependency installation failed. Review pip output before retrying.' }
& $Python -m pip check
if ($LASTEXITCODE -ne 0) { throw 'pip check found conflicting or missing packages.' }

Write-Host "`nAdvanced ML packages installed. Checking runtime capability detection..." -ForegroundColor Green
Push-Location $Backend
try {
    & $Python -c "from app.ml.capabilities import get_capabilities; import json; print(json.dumps(get_capabilities(), indent=2))"
    if ($LASTEXITCODE -ne 0) { throw 'Advanced ML capability check failed.' }
} finally { Pop-Location }
Write-Host "`nDone. Restart the backend. See docs\ADVANCED_AI_ML.md for model setup and scheduled retraining." -ForegroundColor Green
