$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $ProjectRoot 'backend'
$Frontend = Join-Path $ProjectRoot 'frontend'

Write-Host "FinSight AI Enterprise 3.1.0 - local setup" -ForegroundColor Cyan
Set-Location $ProjectRoot

try { & py -3.12 --version | Out-Host } catch {
    throw "Python 3.12 was not found. Install Python 3.12 x64 and retry: https://www.python.org/downloads/"
}
if ($LASTEXITCODE -ne 0) { throw "Python 3.12 is required. Use 'py -3.12 --version' to verify." }

$nodeVersion = (& node --version).Trim()
if ($LASTEXITCODE -ne 0) { throw "Install Node.js 20.19+ or 22.12+ (64-bit)." }
$nodeParts = $nodeVersion.TrimStart('v').Split('.')
$nodeMajor = [int]$nodeParts[0]
$nodeMinor = [int]$nodeParts[1]
$nodeSupported = ($nodeMajor -eq 20 -and $nodeMinor -ge 19) -or `
    ($nodeMajor -eq 22 -and $nodeMinor -ge 12) -or ($nodeMajor -gt 22)
if (-not $nodeSupported) {
    throw "Node.js 20.19+ or 22.12+ is required. Detected $nodeVersion. Install a supported LTS release."
}

if (!(Test-Path (Join-Path $Backend '.venv\Scripts\python.exe'))) {
    Write-Host "Creating Python 3.12 virtual environment..." -ForegroundColor Yellow
    & py -3.12 -m venv (Join-Path $Backend '.venv')
}
$Python = Join-Path $Backend '.venv\Scripts\python.exe'

$EnvPath = Join-Path $ProjectRoot '.env'
if (!(Test-Path $EnvPath)) {
    Copy-Item (Join-Path $ProjectRoot '.env.example') $EnvPath
    Write-Host "Created .env from the safe template." -ForegroundColor Green
}
$envLines = @(Get-Content -LiteralPath $EnvPath)
$secretLine = $envLines | Where-Object { $_ -match '^JWT_SECRET=' } | Select-Object -First 1
$currentSecret = if ($secretLine) { $secretLine.Substring('JWT_SECRET='.Length).Trim() } else { '' }
if ($currentSecret.Length -lt 48 -or $currentSecret -match '^REPLACE_') {
    $bytes = New-Object byte[] 48
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $rng.Dispose()
    $secret = [Convert]::ToBase64String($bytes).Replace('+','-').Replace('/','_').TrimEnd('=')
    if ($secretLine) {
        $envLines = @($envLines | ForEach-Object { if ($_ -match '^JWT_SECRET=') { "JWT_SECRET=$secret" } else { $_ } })
    } else {
        $envLines += "JWT_SECRET=$secret"
    }
    Set-Content -LiteralPath $EnvPath -Value $envLines -Encoding ASCII
    Write-Host "Generated a new JWT secret in .env. Keep this file private." -ForegroundColor Green
} else {
    Write-Host "Existing valid JWT secret found; leaving it unchanged." -ForegroundColor Yellow
}
$bootstrapLine = $envLines | Where-Object { $_ -match '^BOOTSTRAP_SECRET=' } | Select-Object -First 1
$currentBootstrap = if ($bootstrapLine) { $bootstrapLine.Substring('BOOTSTRAP_SECRET='.Length).Trim() } else { '' }
if ($currentBootstrap.Length -lt 32 -or $currentBootstrap -match '^REPLACE_') {
    $bytes = New-Object byte[] 48
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $rng.Dispose()
    $bootstrap = [Convert]::ToBase64String($bytes).Replace('+','-').Replace('/','_').TrimEnd('=')
    if ($bootstrapLine) {
        $envLines = @($envLines | ForEach-Object { if ($_ -match '^BOOTSTRAP_SECRET=') { "BOOTSTRAP_SECRET=$bootstrap" } else { $_ } })
    } else {
        $envLines += "BOOTSTRAP_SECRET=$bootstrap"
    }
    Set-Content -LiteralPath $EnvPath -Value $envLines -Encoding ASCII
    Write-Host "Generated a one-time bootstrap key in .env. Keep this file private." -ForegroundColor Green
} else {
    Write-Host "Existing bootstrap key found; leaving it unchanged." -ForegroundColor Yellow
}
# Local mode must use the project-local SQLite database even if this .env was
# previously used for a Docker/remote-database setup. Preserve all other secrets.
$envLines = @($envLines | Where-Object { $_ -notmatch '^(APP_ENV|DATABASE_URL|UPLOAD_DIR)=' })
$envLines += @('APP_ENV=development', 'DATABASE_URL=sqlite:///./data/finsight.db', 'UPLOAD_DIR=./uploads')
Set-Content -LiteralPath $EnvPath -Value $envLines -Encoding ASCII

New-Item -ItemType Directory -Force -Path (Join-Path $Backend 'data'), (Join-Path $Backend 'uploads') | Out-Null

Write-Host "Installing lightweight Python dependencies (no Torch, Chroma or model weights)..." -ForegroundColor Yellow
& $Python -m pip install --no-cache-dir --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "Could not upgrade pip." }
& $Python -m pip install --no-cache-dir -r (Join-Path $Backend 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw "Python dependency installation failed." }

Write-Host "Installing frontend dependencies from the committed package-lock.json..." -ForegroundColor Yellow
Push-Location $Frontend
try {
    & npm ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw "Frontend dependency installation failed. Check npm registry connectivity and retry." }
} finally { Pop-Location }

Write-Host "`nSetup completed." -ForegroundColor Green
Write-Host "1) Backend terminal:" -ForegroundColor Cyan
Write-Host "   Set-Location '$Backend'"
Write-Host "   .\.venv\Scripts\Activate.ps1"
Write-Host "   python -m uvicorn app.main:app --reload --port 8000"
Write-Host "2) Frontend terminal:" -ForegroundColor Cyan
Write-Host "   Set-Location '$Frontend'"
Write-Host "   npm run dev"
Write-Host "3) Open http://localhost:5173 and create the first administrator account." -ForegroundColor Green
