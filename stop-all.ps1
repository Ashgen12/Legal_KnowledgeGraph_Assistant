$ErrorActionPreference = "Continue"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$runtimeDir = Join-Path $root ".runtime"

$backendPidPath = Join-Path $runtimeDir "backend.pid"
$frontendPidPath = Join-Path $runtimeDir "frontend.pid"

function Stop-FromPidFile {
    param(
        [string]$PidFile,
        [string]$Label
    )

    if (-not (Test-Path $PidFile)) {
        Write-Host "$Label pid file not found: $PidFile"
        return
    }

    $pidValue = Get-Content -Path $PidFile -ErrorAction SilentlyContinue
    if ([string]::IsNullOrWhiteSpace($pidValue)) {
        Write-Host "$Label pid file is empty."
        Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
        return
    }

    try {
        $proc = Get-Process -Id ([int]$pidValue) -ErrorAction Stop
        Stop-Process -Id $proc.Id -Force -ErrorAction Stop
        Write-Host "Stopped $Label process PID $pidValue"
    }
    catch {
        Write-Host "No running $Label process found for PID $pidValue"
    }

    Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
}

Stop-FromPidFile -PidFile $backendPidPath -Label "backend"
Stop-FromPidFile -PidFile $frontendPidPath -Label "frontend"