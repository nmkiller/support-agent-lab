param([switch]$NoBrowser)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"
$pidPath = Join-Path $projectRoot ".demo_server.pid"
$stdoutPath = Join-Path $projectRoot "demo_server.out.log"
$stderrPath = Join-Path $projectRoot "demo_server.error.log"
$demoPort = 8765
$demoUrl = "http://127.0.0.1:$demoPort/demo"
$healthUrl = "http://127.0.0.1:$demoPort/health"

function Open-DemoPage {
    if (-not $NoBrowser) { Start-Process $demoUrl }
}

if (-not (Test-Path -LiteralPath $pythonPath)) {
    Write-Host "Project environment not found: $pythonPath" -ForegroundColor Red
    Write-Host "Please install the project dependencies first."
    if (-not $NoBrowser) { Read-Host "Press Enter to close" }
    exit 1
}

if (Test-Path -LiteralPath $pidPath) {
    $savedPid = Get-Content -LiteralPath $pidPath -ErrorAction SilentlyContinue
    if ($savedPid -match '^\d+$') {
        $existingProcess = Get-Process -Id ([int]$savedPid) -ErrorAction SilentlyContinue
        if ($null -ne $existingProcess) {
            $existingDetails = Get-CimInstance Win32_Process -Filter "ProcessId=$savedPid" -ErrorAction SilentlyContinue
            $expectedCommand = "*$projectRoot*support_agent.api:app*--port*$demoPort*"
            if ($null -ne $existingDetails -and $existingDetails.CommandLine -like $expectedCommand) {
                try {
                    Invoke-WebRequest -Uri $healthUrl -UseBasicParsing -TimeoutSec 2 | Out-Null
                    Write-Host "Demo is already running. Opening the page..." -ForegroundColor Green
                    Open-DemoPage
                    exit 0
                }
                catch { Write-Host "Removing a stale process record..." -ForegroundColor Yellow }
            }
        }
    }
    Remove-Item -LiteralPath $pidPath -Force -ErrorAction SilentlyContinue
}

$occupiedPort = Get-NetTCPConnection -LocalPort $demoPort -State Listen -ErrorAction SilentlyContinue
if ($null -ne $occupiedPort) {
    Write-Host "Port $demoPort is already used by another program." -ForegroundColor Red
    if (-not $NoBrowser) { Read-Host "Press Enter to close" }
    exit 1
}

$env:MODEL_BACKEND = "fake"
$env:DATABASE_URL = "sqlite+pysqlite:///./demo_ui.db"
$env:DEMO_MODE = "true"

Write-Host "Starting the multi-agent support demo..."
$serverProcess = Start-Process `
    -FilePath $pythonPath `
    -ArgumentList @("-m", "uvicorn", "support_agent.api:app", "--host", "127.0.0.1", "--port", "$demoPort") `
    -WorkingDirectory $projectRoot `
    -RedirectStandardOutput $stdoutPath `
    -RedirectStandardError $stderrPath `
    -WindowStyle Hidden `
    -PassThru

for ($attempt = 1; $attempt -le 30; $attempt++) {
    $serverProcess.Refresh()
    if ($serverProcess.HasExited) { break }
    try {
        Invoke-WebRequest -Uri $healthUrl -UseBasicParsing -TimeoutSec 1 | Out-Null
        $listener = Get-NetTCPConnection -LocalPort $demoPort -State Listen -ErrorAction Stop |
            Select-Object -First 1
        Set-Content -LiteralPath $pidPath -Value $listener.OwningProcess
        Write-Host "Started successfully. Opening the demo page..." -ForegroundColor Green
        Open-DemoPage
        exit 0
    }
    catch { Start-Sleep -Milliseconds 500 }
}

if (-not $serverProcess.HasExited) {
    Stop-Process -Id $serverProcess.Id -Force -ErrorAction SilentlyContinue
}
$listener = Get-NetTCPConnection -LocalPort $demoPort -State Listen -ErrorAction SilentlyContinue |
    Select-Object -First 1
if ($null -ne $listener) {
    $listenerDetails = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)" -ErrorAction SilentlyContinue
    if ($listenerDetails.CommandLine -like "*$projectRoot*support_agent.api:app*--port*$demoPort*") {
        Stop-Process -Id $listener.OwningProcess -Force -ErrorAction SilentlyContinue
    }
}
Remove-Item -LiteralPath $pidPath -Force -ErrorAction SilentlyContinue
Write-Host "Startup failed. See: $stderrPath" -ForegroundColor Red
if (-not $NoBrowser) { Read-Host "Press Enter to close" }
exit 1
