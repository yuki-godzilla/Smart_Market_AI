from __future__ import annotations

import json
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pytest

from backend.server_ops.launcher import (
    EXIT_INTERRUPTED,
    ServerLockUnavailable,
    consume_supervisor_stop_request,
    is_smai_healthy,
    optimized_child_environment,
    resilient_restart_delay,
    run_server,
    server_lock,
    should_leave_resilient_launcher,
    streamlit_command,
    streamlit_creation_flags,
    supervise_streamlit,
    wait_for_streamlit,
    write_runtime_lifecycle,
)


def test_optimized_child_environment_bounds_nested_numerical_threads() -> None:
    environment = optimized_child_environment({"PATH": "test"})

    assert environment["OPENBLAS_NUM_THREADS"] == "1"
    assert environment["OMP_NUM_THREADS"] == "1"
    assert environment["MKL_NUM_THREADS"] == "1"
    assert environment["NUMEXPR_MAX_THREADS"] == "4"


def test_optimized_child_environment_preserves_operator_override() -> None:
    environment = optimized_child_environment({"OPENBLAS_NUM_THREADS": "2"})

    assert environment["OPENBLAS_NUM_THREADS"] == "2"


def test_resilient_restart_delay_uses_bounded_exponential_backoff() -> None:
    assert [resilient_restart_delay(index) for index in range(7)] == [
        2.0,
        4.0,
        8.0,
        16.0,
        32.0,
        60.0,
        60.0,
    ]


def test_streamlit_command_uses_expected_lan_settings() -> None:
    command = streamlit_command("localhost")

    assert command[:4] == [sys.executable, "-m", "streamlit", "run"]
    assert "ui/app.py" in command
    assert command[command.index("--server.address") + 1] == "0.0.0.0"
    assert command[command.index("--server.port") + 1] == "8501"
    assert command[command.index("--server.headless") + 1] == "true"
    assert command[command.index("--server.runOnSave") + 1] == "false"
    assert command[command.index("--browser.serverAddress") + 1] == "localhost"


def test_runtime_lifecycle_is_written_atomically(tmp_path: Path) -> None:
    lifecycle = tmp_path / "runtime_lifecycle.json"

    write_runtime_lifecycle("starting", "test startup", pid=1234, path=lifecycle)

    payload = json.loads(lifecycle.read_text(encoding="utf-8"))
    assert payload["phase"] == "STARTING"
    assert payload["detail"] == "test startup"
    assert payload["pid"] == 1234
    assert payload["port"] == 8501
    assert payload["updated_at"]
    assert not lifecycle.with_suffix(".tmp").exists()


def test_server_lock_allows_only_one_launcher_and_is_reusable() -> None:
    lock_path = Path("data/ops/server_ops") / f"test-streamlit-{uuid4().hex}.lock"
    try:
        with server_lock(lock_path):
            with pytest.raises(ServerLockUnavailable):
                with server_lock(lock_path):
                    pass

        with server_lock(lock_path):
            pass
    finally:
        lock_path.unlink(missing_ok=True)


def test_resilient_wait_ignores_console_interrupt() -> None:
    class Process:
        def __init__(self) -> None:
            self.wait_count = 0

        def wait(self, timeout=None) -> int:
            self.wait_count += 1
            if self.wait_count == 1:
                raise KeyboardInterrupt
            return 0

        def poll(self):
            return None

    process = Process()

    assert wait_for_streamlit(process, resilient=True) == 0  # type: ignore[arg-type]
    assert process.wait_count == 2


def test_non_resilient_wait_stops_streamlit_after_console_interrupt() -> None:
    class Process:
        def __init__(self) -> None:
            self.wait_count = 0
            self.terminated = False

        def wait(self, timeout=None) -> int:
            self.wait_count += 1
            if self.wait_count == 1:
                raise KeyboardInterrupt
            return 130

        def terminate(self) -> None:
            self.terminated = True

    process = Process()

    assert wait_for_streamlit(process, resilient=False) == EXIT_INTERRUPTED  # type: ignore[arg-type]
    assert process.terminated is True


def test_resilient_creation_flags_are_windows_only(monkeypatch) -> None:
    monkeypatch.setattr("backend.server_ops.launcher.sys.platform", "linux")

    assert streamlit_creation_flags(resilient=True) == 0


def test_visible_console_keeps_the_resilient_child_window_available(monkeypatch) -> None:
    monkeypatch.setattr("backend.server_ops.launcher.sys.platform", "win32")

    assert streamlit_creation_flags(
        resilient=True,
        visible_console=True,
    ) == getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


def test_resilient_wait_returns_when_child_already_stopped() -> None:
    class Process:
        def wait(self, timeout=None) -> int:
            raise KeyboardInterrupt

        def poll(self) -> int:
            return 1

    assert wait_for_streamlit(Process(), resilient=True) == 1  # type: ignore[arg-type]


def test_resilient_supervisor_restarts_after_clean_streamlit_exit(monkeypatch) -> None:
    starts: list[object] = []

    class Process:
        pid = 101

    def fake_popen(*_args, **_kwargs):
        process = Process()
        starts.append(process)
        if len(starts) == 3:
            raise RuntimeError("stop test loop")
        return process

    monkeypatch.setattr("backend.server_ops.launcher.subprocess.Popen", fake_popen)
    monkeypatch.setattr(
        "backend.server_ops.launcher.wait_for_streamlit_ready", lambda *_args, **_kwargs: True
    )
    monkeypatch.setattr(
        "backend.server_ops.launcher.wait_for_streamlit", lambda *_args, **_kwargs: 0
    )
    monkeypatch.setattr("backend.server_ops.launcher.time.sleep", lambda _seconds: None)
    monkeypatch.setattr(
        "backend.server_ops.launcher.should_leave_resilient_launcher", lambda: False
    )
    monkeypatch.setattr(
        "backend.server_ops.launcher.write_runtime_lifecycle", lambda *_args, **_kwargs: None
    )

    with pytest.raises(RuntimeError, match="stop test loop"):
        supervise_streamlit("localhost", resilient=True)

    assert len(starts) == 3


def test_resilient_supervisor_leaves_after_explicit_stop_request(
    monkeypatch, tmp_path: Path
) -> None:
    request_path = tmp_path / "streamlit.stop"
    request_path.write_text("maintenance_restart", encoding="ascii")

    class Process:
        pid = 102

    monkeypatch.setattr(
        "backend.server_ops.launcher.subprocess.Popen",
        lambda *_args, **_kwargs: Process(),
    )
    monkeypatch.setattr(
        "backend.server_ops.launcher.wait_for_streamlit_ready", lambda *_args, **_kwargs: True
    )
    monkeypatch.setattr(
        "backend.server_ops.launcher.wait_for_streamlit", lambda *_args, **_kwargs: 1
    )
    monkeypatch.setattr(
        "backend.server_ops.launcher.should_leave_resilient_launcher",
        lambda: should_leave_resilient_launcher(
            stop_path=request_path, intent_path=tmp_path / "intent.json"
        ),
    )
    monkeypatch.setattr(
        "backend.server_ops.launcher.write_runtime_lifecycle", lambda *_args, **_kwargs: None
    )

    assert supervise_streamlit("localhost", resilient=True) == 0
    assert not request_path.exists()


def test_missing_supervisor_stop_request_is_not_consumed(tmp_path: Path) -> None:
    assert consume_supervisor_stop_request(tmp_path / "missing.stop") is False


def test_manual_stop_intent_suppresses_resilient_restart(tmp_path: Path) -> None:
    request_path = tmp_path / "streamlit.stop"
    intent_path = tmp_path / "service_intent.json"
    request_path.write_text("manual_stop", encoding="ascii")
    intent_path.write_text(
        '{"schema_version": 1, "mode": "manual_stop", "status": "requested"}',
        encoding="utf-8",
    )

    assert (
        should_leave_resilient_launcher(
            stop_path=request_path,
            intent_path=intent_path,
        )
        is True
    )
    assert not request_path.exists()


def test_unexpected_exit_intent_allows_resilient_restart(tmp_path: Path) -> None:
    intent_path = tmp_path / "service_intent.json"
    intent_path.write_text(
        '{"schema_version": 1, "mode": "unexpected_exit", "status": "requested"}',
        encoding="utf-8",
    )

    assert (
        should_leave_resilient_launcher(
            stop_path=tmp_path / "missing.stop",
            intent_path=intent_path,
        )
        is False
    )


def test_unknown_intent_is_fail_closed_for_resilient_restart(tmp_path: Path) -> None:
    intent_path = tmp_path / "service_intent.json"
    intent_path.write_text("{broken", encoding="utf-8")

    assert (
        should_leave_resilient_launcher(
            stop_path=tmp_path / "missing.stop",
            intent_path=intent_path,
        )
        is True
    )


def test_supervisor_uses_configured_port_for_process_health_and_lifecycle(monkeypatch) -> None:
    class Process:
        pid = 103

    phases: list[str] = []

    def open_streamlit(command, **_kwargs) -> Process:
        assert command[command.index("--server.port") + 1] == "18573"
        return Process()

    def wait_for_ready(process: Process, *, port: int) -> bool:
        assert process.pid == 103
        assert port == 18573
        return True

    def record_phase(phase: str, _detail: str, *, port: int, pid: int | None = None) -> None:
        assert port == 18573
        if phase == "READY":
            assert pid == 103
        phases.append(phase)

    monkeypatch.setattr(
        "backend.server_ops.launcher.subprocess.Popen",
        open_streamlit,
    )
    monkeypatch.setattr("backend.server_ops.launcher.wait_for_streamlit_ready", wait_for_ready)
    monkeypatch.setattr(
        "backend.server_ops.launcher.wait_for_streamlit", lambda *_args, **_kwargs: 7
    )
    monkeypatch.setattr("backend.server_ops.launcher.write_runtime_lifecycle", record_phase)

    assert supervise_streamlit("localhost", resilient=False, port=18573) == 7
    assert phases == ["STARTING", "READY", "STOPPING"]


def test_smai_health_accepts_streamlit_ok_response(monkeypatch) -> None:
    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

        def read(self) -> bytes:
            return b"ok"

    monkeypatch.setattr(
        "backend.server_ops.launcher.urlopen",
        lambda *_args, **_kwargs: Response(),
    )

    assert is_smai_healthy() is True


def test_launcher_requests_local_llm_startup_without_delaying_streamlit(monkeypatch) -> None:
    started: list[bool] = []
    news_refresh_started: list[bool] = []

    def start_local_llm_startup() -> bool:
        started.append(True)
        return True

    @contextmanager
    def no_lock(*_args, **_kwargs):
        yield

    monkeypatch.setattr("backend.server_ops.launcher.server_lock", no_lock)
    monkeypatch.setattr("backend.server_ops.launcher.is_port_listening", lambda **_kwargs: False)
    monkeypatch.setattr(
        "backend.server_ops.launcher.start_local_llm_startup_in_background",
        start_local_llm_startup,
    )
    monkeypatch.setattr(
        "backend.server_ops.launcher.start_news_background_refresh_scheduler",
        lambda: news_refresh_started.append(True),
    )
    monkeypatch.setattr(
        "backend.server_ops.launcher.supervise_streamlit", lambda *_args, **_kwargs: 0
    )

    assert run_server("localhost", port=8501) == 0
    assert started == [True]
    assert news_refresh_started == [True]
