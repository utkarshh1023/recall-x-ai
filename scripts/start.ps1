# Starts RecallX (API, worker and interface in one process) on http://localhost:8000, or on the next free port. Stop with Ctrl+C.
param([int]$Port = 8000, [switch]$NoBrowser)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
if ($env:OS -eq "Windows_NT") { $python = ".venv\Scripts\python.exe" } else { $python = ".venv/bin/python" }
if (-not (Test-Path $python)) { throw "Run scripts\setup.ps1 first." }
$python = (Resolve-Path $python).Path
if ($env:OS -eq "Windows_NT") {
    # Closing a terminal can leave the old server running and holding the data folder. Stop only this project's own Python.
    $root = (Get-Location).Path + "\"
    $old = Get-Process python -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($root, "OrdinalIgnoreCase") }
    if ($old) { Write-Host "Stopping the copy that is already running"; $old | Stop-Process -Force; Start-Sleep 2 }
}
# Another app may already use the port. Leave it alone and take the next free one.
$wanted = $Port
$used = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() | ForEach-Object { $_.Port }
while ($used -contains $Port) { $Port++ }
if ($Port -ne $wanted) { Write-Host "Port $wanted is used by another app, so RecallX will use $Port" -ForegroundColor Yellow }
Set-Location backend
& $python -m app.cli migrate
if ($LASTEXITCODE -ne 0) { throw "The database could not be prepared." }
if (-not $NoBrowser) {
    Start-Job -ScriptBlock { param($p) for ($i = 0; $i -lt 90; $i++) { Start-Sleep 1; try { Invoke-WebRequest "http://localhost:$p/api/health" -UseBasicParsing | Out-Null; Start-Process "http://localhost:$p"; break } catch { } } } -ArgumentList $Port | Out-Null
}
Write-Host "RecallX is starting on http://localhost:$Port (Ctrl+C stops it)"
& $python -m uvicorn app.main:app --host 127.0.0.1 --port $Port
