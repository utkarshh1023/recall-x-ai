# First-time setup on Windows. Run from the project folder:
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
# Options: -Gpu installs the CUDA build of PyTorch, -Speech also downloads the speech models.
param([switch]$Gpu, [switch]$Speech)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$windows = $env:OS -eq "Windows_NT"

# Dozens of animated progress bars can freeze the terminal of an IDE.
$env:UV_NO_PROGRESS = "1"
$env:HF_HUB_DISABLE_PROGRESS_BARS = "1"
$env:TQDM_DISABLE = "1"
# Few connections at a time: some networks and security tools stall when fifty start at once.
$env:UV_CONCURRENT_DOWNLOADS = "3"
$env:UV_HTTP_TIMEOUT = "45"
$log = Join-Path (Get-Location) "setup.log"
Set-Content $log "Setup started $(Get-Date)"
trap { Add-Content $log "ERROR: $_ $($_.InvocationInfo.PositionMessage)"; Write-Host "`n$_" -ForegroundColor Red; exit 1 }
function Step($text) { Add-Content $log $text; Write-Host "`n== $text" -ForegroundColor Cyan }
function Run([string]$exe, [string[]]$arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "Failed: $exe $($arguments -join ' ')" }
}

Step "Checking for uv (it installs Python 3.12 and the packages)"
$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv -and (Test-Path ".tools\uv.exe")) { $uv = (Resolve-Path ".tools\uv.exe").Path }
if (-not $uv -and $windows) {
    # A private copy inside the project: no administrator rights, no change to PATH.
    $url = "https://github.com/astral-sh/uv/releases/download/0.14.0/uv-x86_64-pc-windows-msvc.zip"
    $sha = "4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f"
    New-Item -ItemType Directory -Force ".tools" | Out-Null
    $ProgressPreference = "SilentlyContinue"
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Write-Host "Downloading uv"
    Invoke-WebRequest $url -OutFile ".tools\uv.zip" -UseBasicParsing
    if ((Get-FileHash ".tools\uv.zip" -Algorithm SHA256).Hash -ne $sha) { throw "The uv download is damaged. Run setup again." }
    Expand-Archive ".tools\uv.zip" ".tools" -Force
    $uv = (Get-ChildItem ".tools" -Recurse -Filter "uv.exe" | Select-Object -First 1).FullName
}
if (-not $uv) { throw "uv was not found. Install it from https://docs.astral.sh/uv/ , open a new terminal and run this script again." }

Step "Creating the Python environment (.venv)"
if ($windows) { $python = ".venv\Scripts\python.exe" } else { $python = ".venv/bin/python" }
if (-not (Test-Path $python)) {
    $base = "3.12"
    if ($windows) {
        # Some security software blocks the folder link uv makes for "3.12", and hard links to its cache.
        # The interpreter itself is installed by then, so use it by its full path.
        $env:UV_PYTHON_INSTALL_DIR = Join-Path (Get-Location) ".tools\python"
        & $uv python install 3.12 --no-bin
        $found = Get-ChildItem ".tools\python\cpython-3.12.*\python.exe" -ErrorAction SilentlyContinue | Select-Object -Last 1
        if (-not $found) { throw "Python 3.12 could not be installed. See the message above." }
        $base = $found.FullName
    }
    Run $uv @("venv", ".venv", "--python", $base, "--clear")
}
if ($windows) { $env:UV_LINK_MODE = "copy" }

Step "Installing packages (about 1.5 GB; quiet until it is done, 5 to 30 minutes)"
New-Item -ItemType Directory -Force ".tools" | Out-Null
$uvlog = ".tools\uv.log"
# A setup that was closed halfway can leave this project's own copy of uv behind, holding the lock.
if ($windows) { Get-Process uv -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $uv } | Stop-Process -Force }
for ($try = 1; $true; $try++) {
    $ErrorActionPreference = "Continue"  # redirected messages of a program are not PowerShell errors
    & $uv -v pip install --python $python -r backend/requirements.txt 2> $uvlog
    $code = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($code -eq 0) { break }
    Get-Content $uvlog -Tail 6
    if ($try -ge 8) { throw "The packages could not be downloaded. Check the connection (a VPN may be in the way) and run setup again; finished downloads are kept." }
    Add-Content $log "Download interrupted, attempt $($try + 1)"
    Write-Host "Interrupted. Continuing where it stopped (attempt $($try + 1) of 8)" -ForegroundColor Yellow
    Start-Sleep 5
}
if ($Gpu) {
    Step "Replacing PyTorch with its CUDA build (about 3 GB)"
    Run $uv @("pip", "install", "--python", $python, "--reinstall-package", "torch", "--torch-backend", "auto", "torch")
}

Step "Writing .env"
if (-not (Test-Path ".env")) {
    $secret = & $python -c "import secrets; print(secrets.token_urlsafe(48))"
    $dbpass = & $python -c "import secrets; print(secrets.token_hex(24))"
    $text = (Get-Content ".env.example") -replace "^SECRET_KEY=.*", "SECRET_KEY=$secret" -replace "^POSTGRES_PASSWORD=.*", "POSTGRES_PASSWORD=$dbpass"
    [IO.File]::WriteAllLines((Join-Path (Get-Location) ".env"), [string[]]$text)
    Write-Host "Created .env with random secrets"
} else { Write-Host ".env already exists, left unchanged" }

Step "Creating the database"
Push-Location backend
try { Run (Resolve-Path "../$python").Path @("-m", "app.cli", "migrate") } finally { Pop-Location }

Step "Downloading the search models (about 220 MB, once)"
Run $python @("scripts/download_models.py")
if ($Speech) { Step "Downloading the speech models (about 235 MB, once)"; Run $python @("scripts/download_models.py", "--speech") }

if (-not (Test-Path "frontend/dist/index.html")) {
    Step "Building the interface"
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "Node.js 22 is needed to build the interface: https://nodejs.org" }
    Push-Location frontend
    try { if ($windows) { Run "npm.cmd" @("ci"); Run "npm.cmd" @("run", "build") } else { Run "npm" @("ci"); Run "npm" @("run", "build") } } finally { Pop-Location }
}
Add-Content $log "DONE"
Write-Host "`nReady. Start RecallX with start.bat, or: powershell -ExecutionPolicy Bypass -File scripts\start.ps1" -ForegroundColor Green
