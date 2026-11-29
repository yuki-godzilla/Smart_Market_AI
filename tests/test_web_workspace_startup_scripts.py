import os
import shutil
import subprocess
import sys
import time
import venv
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def _read(relative: str) -> str:
    return (SCRIPTS / relative).read_text(encoding="utf-8")


def test_runtime_launcher_is_powershell_first_and_file_logged() -> None:
    runtime = _read("start_smai_runtime.ps1")

    assert "backend.server_ops.launcher" in runtime
    assert "--maintenance-startup" in runtime
    assert "--resilient" in runtime
    assert "--browser-address localhost" in runtime
    assert "normal_access_url" in runtime
    assert "runtime.log" in runtime
    assert "$exitCode = & {" in runtime
    assert '$ErrorActionPreference = "Continue"' in runtime
    assert "2>&1 |\n            ForEach-Object { Add-RuntimeLogLine ([string]$_) }" in runtime
    assert "Add-Content -LiteralPath $runtimeLog -Value $Line -Encoding UTF8" in runtime
    assert "        $LASTEXITCODE\n    }" in runtime
    assert "start_smai_server.bat" not in runtime
    assert "cmd.exe" not in runtime.casefold()


@pytest.mark.skipif(sys.platform != "win32", reason="Requires Windows PowerShell.")
def test_logon_recovery_can_write_the_log_while_runtime_is_active(tmp_path: Path) -> None:
    powershell = shutil.which("powershell.exe")
    if powershell is None:
        pytest.skip("Windows PowerShell is unavailable.")

    scripts = tmp_path / "scripts"
    scripts.mkdir()
    runtime = scripts / "start_smai_runtime.ps1"
    shutil.copyfile(SCRIPTS / runtime.name, runtime)
    venv.EnvBuilder(with_pip=False).create(tmp_path / "venv_SMAI")

    backend = tmp_path / "backend"
    server_ops = backend / "server_ops"
    server_ops.mkdir(parents=True)
    (backend / "__init__.py").touch()
    (server_ops / "__init__.py").touch()
    (server_ops / "network.py").write_text(
        'print(\'{"normal_access_url":"http://test:8501",'
        '"local_access_url":"http://localhost:8501"}\')\n',
        encoding="utf-8",
    )
    (server_ops / "launcher.py").write_text(
        "import os, sys, time\n"
        "from pathlib import Path\n"
        "if os.environ.get('SMAI_TEST_RUNTIME_REUSE') == '1':\n"
        "    print('recovery saw healthy runtime', flush=True)\n"
        "    sys.exit(10)\n"
        "print('server child running', flush=True)\n"
        "print('server stderr remains logged', file=sys.stderr, flush=True)\n"
        "Path('launcher-started').touch()\n"
        "deadline = time.monotonic() + 30\n"
        "while not Path('launcher-release').exists() and time.monotonic() < deadline:\n"
        "    time.sleep(0.05)\n",
        encoding="utf-8",
    )
    command = [
        powershell,
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(runtime),
    ]
    env = {**os.environ, "PYTHONPATH": str(tmp_path), "SMAI_TEST_RUNTIME_REUSE": "0"}
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    launch = subprocess.Popen(command, env=env, cwd=tmp_path, creationflags=creation_flags)
    try:
        deadline = time.monotonic() + 10
        while not (tmp_path / "launcher-started").exists():
            assert launch.poll() is None and time.monotonic() < deadline
            time.sleep(0.05)
        recovery = subprocess.run(
            command,
            env={**env, "SMAI_TEST_RUNTIME_REUSE": "1"},
            cwd=tmp_path,
            capture_output=True,
            timeout=12,
            creationflags=creation_flags,
        )
        assert recovery.returncode == 0, recovery.stderr.decode(errors="replace")
        assert launch.poll() is None
        log = (tmp_path / "logs" / "server_ops" / "runtime.log").read_text(encoding="utf-8-sig")
        assert "server child running" in log
        assert "server stderr remains logged" in log
        assert "REUSE Existing SMAI runtime is already healthy." in log
    finally:
        (tmp_path / "launcher-release").touch()
        try:
            launch.wait(timeout=10)
        except subprocess.TimeoutExpired:
            launch.kill()
            launch.wait()


def test_autostart_registers_hidden_runtime_and_disables_legacy_tasks() -> None:
    registration = _read("server_ops/register_smai_autostart_task.ps1")

    assert '"SmartMarketAI-Runtime"' in registration
    assert '"SmartMarketAI-Server-Watch"' in registration
    assert '"SmartMarketAI-LAN-Server"' in registration
    assert '"SmartMarketAI-Server-Autostart"' in registration
    assert "-NonInteractive -WindowStyle Hidden" in registration
    assert "start_smai_runtime.ps1" in registration
    assert "-LogonType S4U" in registration
    assert "-Trigger $serverTrigger" in registration
    assert "Disable-ScheduledTask -TaskName $watchTaskName" in registration
    assert "$env:ComSpec" not in registration
    assert '"SmartMarketAI-Runtime"' in _read("server_ops/unregister_smai_autostart_task.ps1")


def test_watcher_recovers_through_hidden_runtime_launcher() -> None:
    watcher = _read("server_ops/watch_smai_server.ps1")

    assert "start_smai_runtime.ps1" in watcher
    assert "start_smai_server.bat" not in watcher
    assert '"-WindowStyle", "Hidden"' in watcher
    assert "$env:ComSpec" not in watcher
    assert "backend.server_ops.maintenance recovery-allowed" in watcher
    assert "-not $NoRestart -and $LASTEXITCODE -eq 0" in watcher


def test_logon_recovery_reuses_the_hidden_runtime() -> None:
    registration = _read("server_ops/register_smai_logon_recovery_task.ps1")
    runner = _read("start_smai_server_hidden.vbs")
    assert "SmartMarketAI-Server-Logon-Recovery" in registration
    assert "start_smai_server_hidden.vbs" in registration
    assert "start_smai_runtime.ps1" in registration
    assert "start_smai_runtime.ps1" in runner
    assert "start_smai_server.bat" not in runner
    assert "-WindowStyle Hidden" in runner


def test_restart_uses_hidden_runtime_launcher_for_startup_side() -> None:
    restart = _read("server_ops/restart_smai_server.ps1")

    assert "start_smai_runtime.ps1" in restart
    assert "start_smai_server.bat" not in restart
    assert '"-WindowStyle", "Hidden"' in restart
