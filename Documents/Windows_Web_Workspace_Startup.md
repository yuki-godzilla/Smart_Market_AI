# Windows Web Workspace Startup

## Purpose

Smart Market AI runs as a background runtime on Windows. The runtime must not expose CMD, PowerShell, Python, Streamlit, watcher, or duplicate-instance console windows to the interactive user.

The only user-facing local workspace is the pair of browser applications:

- Smart Market AI: `http://localhost:8501`
- SMAI Analytics: `http://localhost:8502`

The Analytics repository owns browser-window opening and placement. This repository owns the SMAI runtime and its supervisor.

## Runtime architecture

`SmartMarketAI-Runtime` is the canonical Scheduled Task. It launches `scripts/start_smai_runtime.ps1` through hidden, non-interactive PowerShell. The script starts the duplicate-safe Python supervisor in `backend.server_ops.launcher` and writes runtime output to `logs/server_ops/runtime.log`.

The runtime preserves:

- LAN binding on the configured port (8501 by default)
- Tailscale/LAN reachability
- duplicate-safe startup lock and health reuse
- maintenance startup state
- resilient Streamlit restart
- Assistant Gateway autostart

The supervisor retries unexpected Streamlit exits with bounded backoff. Explicit stops exit the supervisor successfully so Task Scheduler does not retry them. The legacy watcher task is disabled by default. If run separately, it checks for a stop intent before recovering through `scripts/start_smai_runtime.ps1`.

## Lifecycle telemetry

The runtime publishes `data/ops/server_ops/runtime_lifecycle.json` atomically. Supported phases are:

- `STARTING`
- `READY`
- `DEGRADED`
- `CRITICAL`
- `STOPPING`

SMAI Analytics reads this file so a normal startup or explicit stop/restart is not confused with a service-continuity incident.

## Registering the runtime

From a PowerShell session in the repository root:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\server_ops\register_smai_autostart_task.ps1
```

The script registers `SmartMarketAI-Runtime` and disables any legacy `SmartMarketAI-LAN-Server`, `SmartMarketAI-Server-Autostart` and `SmartMarketAI-Server-Watch` tasks. It starts the runtime after a 60-second delay at Windows startup when registered by an administrator, or at user logon otherwise. The runtime task uses hidden PowerShell and `MultipleInstances IgnoreNew`.

The optional logon recovery task starts the same runtime and shares its startup lock. Register it with `scripts/server_ops/register_smai_logon_recovery_task.ps1`.

## Logs

Operational output is written under `logs/server_ops/`, including:

- `runtime.log`
- `watch_server.log` (when the watcher is run)
- `maintenance.log`

Console UI is not an operational dependency.

## Validation after deployment

On the Windows server PC, verify after logoff/logon or reboot:

1. No CMD, PowerShell, Python, or Streamlit console is visible.
2. The health endpoint on the configured port (by default `http://localhost:8501/_stcore/health`) returns `ok`.
3. LAN and Tailscale access to that port remain available.
4. Re-running the runtime registration/start path does not create a second Streamlit server.
5. A simulated unexpected Streamlit exit in a test environment triggers recovery by the supervisor. An explicit stop leaves the service stopped.
6. `runtime_lifecycle.json` progresses through startup to `READY` with the configured port.

The browser workspace and rightmost-monitor 50/50 layout are documented and registered from the `SMAI_Server_Analytics` repository.
