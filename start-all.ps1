param(
    [string]$BackendHost = "127.0.0.1",
    [int]$BackendPort = 8000,
    [string]$FrontendHost = "127.0.0.1",
    [int]$FrontendPort = 8501
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$runtimeDir = Join-Path $root ".runtime"
New-Item -ItemType Directory -Path $runtimeDir -Force | Out-Null

$backendPidPath = Join-Path $runtimeDir "backend.pid"
$frontendPidPath = Join-Path $runtimeDir "frontend.pid"

$backendOutLog = Join-Path $runtimeDir "backend.out.log"
$backendErrLog = Join-Path $runtimeDir "backend.err.log"
$frontendOutLog = Join-Path $runtimeDir "frontend.out.log"
$frontendErrLog = Join-Path $runtimeDir "frontend.err.log"

function Assert-CommandAvailable {
    param([string]$CommandName)

    if (-not (Get-Command $CommandName -ErrorAction SilentlyContinue)) {
        throw "Required command '$CommandName' was not found in PATH."
    }
}

function Stop-ExistingProcess {
    param(
        [string]$PidFile,
        [string]$Label
    )

    if (-not (Test-Path $PidFile)) {
        return
    }

    $existingPid = Get-Content -Path $PidFile -ErrorAction SilentlyContinue
    if (-not [string]::IsNullOrWhiteSpace($existingPid)) {
        try {
            $proc = Get-Process -Id ([int]$existingPid) -ErrorAction Stop
            Stop-Process -Id $proc.Id -Force -ErrorAction Stop
            Write-Host "Stopped existing $Label process (PID $existingPid)."
        }
        catch {
            Write-Host "No running $Label process found for PID $existingPid."
        }
    }

    Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
}

Assert-CommandAvailable -CommandName "python"
Assert-CommandAvailable -CommandName "chainlit"

Stop-ExistingProcess -PidFile $backendPidPath -Label "backend"
Stop-ExistingProcess -PidFile $frontendPidPath -Label "frontend"

foreach ($logPath in @($backendOutLog, $backendErrLog, $frontendOutLog, $frontendErrLog)) {
    if (Test-Path $logPath) {
        Remove-Item -Path $logPath -Force -ErrorAction SilentlyContinue
    }
}

$backendUrl = "http://$BackendHost`:$BackendPort"
$frontendUrl = "http://$FrontendHost`:$FrontendPort"

$backendArgs = @("-m", "uvicorn", "app.main:app", "--host", $BackendHost, "--port", "$BackendPort")
$backendStartParams = @{
    FilePath = "python"
    ArgumentList = $backendArgs
    WorkingDirectory = $root
    PassThru = $true
    RedirectStandardOutput = $backendOutLog
    RedirectStandardError = $backendErrLog
}
$backendProc = Start-Process @backendStartParams

$oldBackendUrl = $env:BACKEND_URL
$env:BACKEND_URL = $backendUrl

try {
    $frontendArgs = @("run", "app.py", "--host", $FrontendHost, "--port", "$FrontendPort")
    $frontendStartParams = @{
        FilePath = "chainlit"
        ArgumentList = $frontendArgs
        WorkingDirectory = $root
        PassThru = $true
        RedirectStandardOutput = $frontendOutLog
        RedirectStandardError = $frontendErrLog
    }
    $frontendProc = Start-Process @frontendStartParams
}
finally {
    if ($null -ne $oldBackendUrl) {
        $env:BACKEND_URL = $oldBackendUrl
    }
    else {
        Remove-Item Env:BACKEND_URL -ErrorAction SilentlyContinue
    }
}

Set-Content -Path $backendPidPath -Value "$($backendProc.Id)"
Set-Content -Path $frontendPidPath -Value "$($frontendProc.Id)"

Write-Host "Started backend PID: $($backendProc.Id)"
Write-Host "Started frontend PID: $($frontendProc.Id)"
Write-Host "Backend health URL: $backendUrl/health"
Write-Host "Frontend URL: $frontendUrl"
Write-Host "Runtime files: $runtimeDir"