[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$runtimeTaskName = "SmartMarketAI-Runtime"
$watchTaskName = "SmartMarketAI-Server-Watch"
$legacyTaskNames = @(
    "SmartMarketAI-LAN-Server",
    "SmartMarketAI-Server-Autostart"
)
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$runtimeScript = Join-Path $projectRoot "scripts\start_smai_runtime.ps1"
$powershell = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"

if (-not (Test-Path -LiteralPath $runtimeScript -PathType Leaf)) {
    throw "Required script was not found: $runtimeScript"
}

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principalCheck = [Security.Principal.WindowsPrincipal]::new($identity)
$userId = $identity.Name
$isAdministrator = $principalCheck.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

if ($isAdministrator) {
    $principal = New-ScheduledTaskPrincipal -UserId $userId -LogonType S4U -RunLevel Highest
    $serverTrigger = New-ScheduledTaskTrigger -AtStartup
    $triggerDescription = "Windows startup"
} else {
    $principal = New-ScheduledTaskPrincipal `
        -UserId $userId `
        -LogonType Interactive `
        -RunLevel Limited
    $serverTrigger = New-ScheduledTaskTrigger -AtLogOn -User $userId
    $triggerDescription = "user logon"
}
$serverTrigger.Delay = "PT1M"
$settings = New-ScheduledTaskSettingsSet `
    -MultipleInstances IgnoreNew `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -StartWhenAvailable

foreach ($legacyTaskName in $legacyTaskNames) {
    $legacy = Get-ScheduledTask -TaskName $legacyTaskName -ErrorAction SilentlyContinue
    if ($null -ne $legacy) {
        Disable-ScheduledTask -TaskName $legacyTaskName | Out-Null
        Write-Host "[SMAI] Disabled legacy startup task: $legacyTaskName"
    }
}

# The web application is the only server process started by this registration.
# Keep the former watchdog task disabled if it was registered previously.
$watch = Get-ScheduledTask -TaskName $watchTaskName -ErrorAction SilentlyContinue
if ($null -ne $watch) {
    Disable-ScheduledTask -TaskName $watchTaskName -ErrorAction Stop | Out-Null
    if ($watch.State -eq "Running") {
        Stop-ScheduledTask -TaskName $watchTaskName -ErrorAction Stop
    }
    Write-Host "[SMAI] Disabled former startup watcher: $watchTaskName"
}

$arguments = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$runtimeScript`""
$action = New-ScheduledTaskAction -Execute $powershell -Argument $arguments -WorkingDirectory $projectRoot
$task = New-ScheduledTask `
    -Action $action `
    -Trigger $serverTrigger `
    -Principal $principal `
    -Settings $settings `
    -Description "Start Smart Market AI runtime without a visible console."
Register-ScheduledTask -TaskName $runtimeTaskName -InputObject $task -Force | Out-Null
Write-Host "[OK] Registered hidden task: $runtimeTaskName"
Write-Host "[SMAI] Main server starts 60 seconds after $triggerDescription."
