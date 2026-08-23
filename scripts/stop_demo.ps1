$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$pidPath = Join-Path $projectRoot ".demo_server.pid"
$demoPort = 8765

if (-not (Test-Path -LiteralPath $pidPath)) {
    Write-Host "The demo is not running." -ForegroundColor Yellow
    Start-Sleep -Seconds 2
    exit 0
}

$savedPid = Get-Content -LiteralPath $pidPath -ErrorAction SilentlyContinue
if ($savedPid -notmatch '^\d+$') {
    Remove-Item -LiteralPath $pidPath -Force -ErrorAction SilentlyContinue
    Write-Host "Removed an invalid process record." -ForegroundColor Yellow
    Start-Sleep -Seconds 2
    exit 0
}

$serverProcess = Get-Process -Id ([int]$savedPid) -ErrorAction SilentlyContinue
if ($null -eq $serverProcess) {
    Remove-Item -LiteralPath $pidPath -Force -ErrorAction SilentlyContinue
    Write-Host "The demo is already stopped." -ForegroundColor Green
    Start-Sleep -Seconds 2
    exit 0
}

$processDetails = Get-CimInstance Win32_Process -Filter "ProcessId=$($serverProcess.Id)" -ErrorAction SilentlyContinue
$expectedCommand = "*$projectRoot*support_agent.api:app*--port*$demoPort*"
if ($null -eq $processDetails -or $processDetails.CommandLine -notlike $expectedCommand) {
    Remove-Item -LiteralPath $pidPath -Force -ErrorAction SilentlyContinue
    Write-Host "The saved PID belongs to another program; it was not stopped." -ForegroundColor Red
    Start-Sleep -Seconds 3
    exit 1
}

Stop-Process -Id $serverProcess.Id -Force
Remove-Item -LiteralPath $pidPath -Force -ErrorAction SilentlyContinue
Write-Host "The demo has been stopped safely." -ForegroundColor Green
Start-Sleep -Seconds 2
