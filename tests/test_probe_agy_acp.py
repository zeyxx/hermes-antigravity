"""Offline tests for tools/probe_agy_acp.py.

Every test drives the probe as a subprocess against a fake ACP agent
(tests/fakes/fake_agy_acp.py); nothing here spawns `agy` or touches the network.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tools" / "probe_agy_acp.py"
FAKE = ROOT / "tests" / "fakes" / "fake_agy_acp.py"


def _load_probe_module():
    spec = importlib.util.spec_from_file_location("probe_agy_acp_under_test", PROBE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _probe(extra_args: list[str], *, env: dict | None = None, timeout: float = 60):
    full_env = dict(os.environ)
    full_env.pop("ANTIGRAVITY_ACP_COMMAND", None)
    full_env.pop("ANTIGRAVITY_ACP_ARGS", None)
    full_env.update(env or {})
    done = subprocess.run(
        [sys.executable, str(PROBE), *extra_args],
        capture_output=True, text=True, env=full_env, timeout=timeout, check=False,
    )
    return done


def _fake_cli(mode: str, *, answer_path: str = "", timeout: float = 10,
              extra_args: list | None = None):
    args = ["--command", sys.executable, "--args", json.dumps([str(FAKE), "acp"]),
            "--timeout", str(timeout), *(extra_args or [])]
    env = {"FAKE_AGY_MODE": mode, "FAKE_AGY_ANSWER": answer_path}
    return _probe(args, env=env)


def test_dry_run_prints_argv_without_spawning():
    done = _probe(["--dry-run", "--command", "/nonexistent/agy-xyz"])
    assert done.returncode == 0, done.stderr
    payload = json.loads(done.stdout)
    assert payload["argv"] == ["/nonexistent/agy-xyz", "acp"]
    assert payload.get("dry_run") is True
    assert "models" not in payload


def test_args_accept_json_array_with_windows_backslashes():
    raw = json.dumps([r"C:\Users\me\fake agy.py", "acp"])
    done = _probe(["--dry-run", "--command", sys.executable, "--args", raw])
    assert done.returncode == 0, done.stderr
    payload = json.loads(done.stdout)
    assert payload["argv"] == [sys.executable, r"C:\Users\me\fake agy.py", "acp"]


def test_redact_hides_marker_secret():
    module = _load_probe_module()
    marker = "MARKER-abc-def-123"
    os.environ["PROBE_API_KEY"] = marker
    try:
        out = module._redact(f"value={marker} and Bearer abcdef12345678")
    finally:
        os.environ.pop("PROBE_API_KEY", None)
    assert marker not in out
    assert "abcdef12345678" not in out


def test_probe_reports_models_and_timings():
    done = _fake_cli("normal")
    assert done.returncode == 0, done.stdout + done.stderr
    report = json.loads(done.stdout)
    assert report["ok"] is True, report.get("error")
    assert report["models"] == ["fake-model-a"]
    assert report["models_disabled"] == 1
    assert report["stop_reason"] == "end_turn"
    assert report["init_ms"] >= 0
    assert report["ttft_ms"] is not None
    assert report["turn_s"] >= 0
    assert report["reply"] == "OK"
    assert report["update_kinds"].get("agent_message_chunk") == 1
    assert report["tool_calls"] == [
        {"toolCallId": "call-1", "title": "list files", "kind": "read", "status": "completed"}
    ]
    assert report["update_keys"]["tool_call"] == [
        "kind", "sessionUpdate", "status", "title", "toolCallId"
    ]
    assert report["permission_requests"] == 0
    assert report["exit_code"] is not None


def test_permission_request_is_answered_cancelled():
    with tempfile.TemporaryDirectory() as directory:
        answer_path = os.path.join(directory, "answer.txt")
        done = _fake_cli("permission", answer_path=answer_path)
        assert done.returncode == 0, done.stdout + done.stderr
        report = json.loads(done.stdout)
        assert report["permission_requests"] == 1
        assert Path(answer_path).read_text(encoding="utf-8") == "cancelled"


def test_permission_answer_allow_selects_an_allow_option():
    with tempfile.TemporaryDirectory() as directory:
        answer_path = os.path.join(directory, "answer.txt")
        done = _fake_cli("permission", answer_path=answer_path,
                         extra_args=["--permission-answer", "allow"])
        assert done.returncode == 0, done.stdout + done.stderr
        report = json.loads(done.stdout)
        assert report["permission_requests"] == 1
        assert Path(answer_path).read_text(encoding="utf-8") == "selected"
        assert report["permission_answer"] == "selected:allow"


def test_auth_error_code_is_reported():
    done = _fake_cli("auth_error")
    assert done.returncode == 1
    report = json.loads(done.stdout)
    assert report["ok"] is False
    assert report["auth_error_code"] == -32000
    assert "Authentication required" in (report["error"] or "")


def test_hang_is_killed_after_timeout():
    started = time.monotonic()
    done = _fake_cli("hang", timeout=1)
    elapsed = time.monotonic() - started
    assert done.returncode == 1
    assert elapsed < 30
    report = json.loads(done.stdout)
    assert report["ok"] is False
    assert "timeout" in (report["error"] or "").lower(), report.get("error")
    assert report["exit_code"] is not None


def test_dry_run_redacts_credential_args():
    marker = "sk-" + "live" + "AbCdEf123456"
    raw = json.dumps(["acp", "--token", marker])
    done = _probe(["--dry-run", "--args", raw])
    assert done.returncode == 0, done.stderr
    assert marker not in done.stdout
    payload = json.loads(done.stdout)
    assert payload["argv"][0] == "agy"
    assert payload["argv"][1] == "acp"
    assert "***" in " ".join(payload["argv"])


def _alive(pid: int) -> bool:
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    done = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
        capture_output=True, text=True, timeout=30, check=False,
    )
    return str(pid) in (done.stdout or "")


def test_timeout_kills_descendants_of_launcher():
    """A launcher that spawns a helper must not leave that helper running after a timeout."""
    with tempfile.TemporaryDirectory() as directory:
        launcher = Path(directory) / "launcher.py"
        pidfile = Path(directory) / "child.pid"
        launcher.write_text(
            "import subprocess, sys, time\n"
            "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(3600)'],\n"
            "                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,\n"
            "                         stderr=subprocess.DEVNULL)\n"
            f"open({str(pidfile)!r}, 'w').write(str(child.pid))\n"
            "time.sleep(3600)\n",
            encoding="utf-8",
        )
        args = [
            "--command", sys.executable,
            "--args", json.dumps([str(launcher), "acp"]),
            "--timeout", "2",
        ]
        done = _probe(args, timeout=60)
        report = json.loads(done.stdout)
        assert done.returncode == 1
        assert "timeout" in (report["error"] or "").lower(), report.get("error")
        assert pidfile.exists(), "launcher never wrote its child pid"
        pid = int(pidfile.read_text(encoding="utf-8").strip())
        assert not _alive(pid), f"descendant {pid} survived the probe timeout"


def test_stderr_secret_is_redacted():
    done = _fake_cli("stderr_secret")
    assert "FAKE-SECRET-TOKEN" not in done.stdout
    report = json.loads(done.stdout)
    assert any("***" in line for line in report["stderr_excerpt"]), report["stderr_excerpt"]
