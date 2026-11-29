[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $projectRoot "venv_SMAI\Scripts\python.exe"
$logDir = Join-Path $projectRoot "logs\server_ops"
$runtimeLog = Join-Path $logDir "runtime.log"

New-Item -ItemType Directory -Force -Path $logDir | Out-Null

function Add-RuntimeLogLine {
    param([string]$Line)

    # Each append releases the shared log before waiting for more child output.
    # Retry briefly if the boot and logon tasks append at the same time.
    for ($attempt = 1; $attempt -le 5; $attempt++) {
        try {
            Add-Content -LiteralPath $runtimeLog -Value $Line -Encoding UTF8 -ErrorAction Stop
            return
        } catch [System.IO.IOException] {
            $errorCode = $_.Exception.HResult -band 0xFFFF
            if ($attempt -eq 5 -or $errorCode -notin @(32, 33)) { throw }
            Start-Sleep -Milliseconds 100
        }
    }
}

function Write-RuntimeLog {
    param([string]$Message)
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-RuntimeLogLine "$stamp $Message"
}

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    Write-RuntimeLog "ERROR Python virtual environment not found: $python"
    exit 1
}

$env:SMAI_PERFORMANCE_PROFILE = if ($env:SMAI_PERFORMANCE_PROFILE) { $env:SMAI_PERFORMANCE_PROFILE } else { "workstation" }
if ([string]::IsNullOrWhiteSpace($env:SMAI_ASSISTANT_GATEWAY_AUTOSTART)) {
    $env:SMAI_ASSISTANT_GATEWAY_AUTOSTART = "1"
}
if ([string]::IsNullOrWhiteSpace($env:SMAI_CONFIG_FILE)) {
    $env:SMAI_CONFIG_FILE = Join-Path $projectRoot "config\server.yaml"
}

Push-Location $projectRoot
try {
    $network = & $python -m backend.server_ops.network --emit-json | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $null -eq $network) {
        Write-RuntimeLog "ERROR SMAI network settings could not be resolved."
        exit 2
    }
    Write-RuntimeLog "START SmartMarketAI Runtime. profile=$($env:SMAI_PERFORMANCE_PROFILE)"
    Write-RuntimeLog "[SMAI] Normal access: $($network.normal_access_url)"
    Write-RuntimeLog "[SMAI] Server-local check: $($network.local_access_url)"
    $exitCode = & {
        # Windows PowerShell reports redirected native stderr as errors.
        $ErrorActionPreference = "Continue"
        & $python -m backend.server_ops.launcher --browser-address localhost --maintenance-startup --resilient 2>&1 |
            ForEach-Object { Add-RuntimeLogLine ([string]$_) }
        $LASTEXITCODE
    }
    if ($exitCode -eq 10) {
        Write-RuntimeLog "REUSE Existing SMAI runtime is already healthy."
        exit 0
    }
    Write-RuntimeLog "STOP Runtime exited with code $exitCode."
    exit $exitCode
} catch {
    Write-RuntimeLog "ERROR $($_.Exception.Message)"
    exit 1
} finally {
    Pop-Location
}
