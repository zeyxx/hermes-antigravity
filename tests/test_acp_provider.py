"""Offline tests for the opt-in Antigravity ACP provider (``acp.py``).

No ``agy`` binary, no account, no network: every spawn goes to the fake ACP agent
in ``tests/fakes/fake_agy_acp.py`` (scripted via environment variables), and
``--dry`` paths never spawn at all.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import acp as _acp
from providers import get_provider_profile, register_provider

_FAKE = Path(__file__).resolve().parent / "fakes" / "fake_agy_acp.py"
_FAKE_AGY_ENV_KEYS = (
    "FAKE_AGY_STATE", "FAKE_AGY_MODE", "FAKE_AGY_SCRIPT", "FAKE_AGY_ADVERTISE",
    "FAKE_AGY_ANSWER", "FAKE_AGY_LOG",
)
_PARENT_ENV_KEYS = (
    *_FAKE_AGY_ENV_KEYS, "ANTIGRAVITY_ACP_COMMAND", "ANTIGRAVITY_ACP_ARGS",
)
_RUNTIME_ENV_KEYS = (
    "PATH", "HOME", "HERMES_HOME", "LANG", "LC_ALL", "TMPDIR", "TMP", "TEMP", "TERM",
    "USERPROFILE", "SYSTEMROOT", "SystemRoot", "APPDATA", "LOCALAPPDATA", "PATHEXT", "COMSPEC",
)

_ACP_AVAILABLE = hasattr(_acp, "antigravity_acp_profile")


def _load_repo_package(name: str):
    """Import the repo ``__init__.py`` as a package (relative imports resolved)."""
    repo = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location(
        name, repo / "__init__.py", submodule_search_locations=[str(repo)]
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop(name, None)
        for key in [k for k in sys.modules if k.startswith(f"{name}.")]:
            sys.modules.pop(key, None)
    return mod


class _TestModelHost:
    """SDK host double: runtime allowlist plus the fake agent's driver variables."""

    def process_env(self, keep: tuple[str, ...]) -> dict[str, str]:
        names = dict.fromkeys((*_RUNTIME_ENV_KEYS, *_FAKE_AGY_ENV_KEYS, *keep))
        return {name: os.environ[name] for name in names if name in os.environ}


_SDK_PROFILE = None
if _ACP_AVAILABLE:
    from acp import ACP_SIGNIN_HINT
    from hermes_cli.plugin_sdk.model_publish import publish_profiles

    def _register_sdk_profile(profile):
        published.append(profile)
        register_provider(profile)

    published = []
    _SDK_PROFILE = None
    publish_profiles(
        _load_repo_package("antigravity_acp_sdk_under_test"),
        _register_sdk_profile,
        read_secret=lambda name: os.environ.get(name) or None,
        host=_TestModelHost(),
    )
    assert len(published) == 1
    _SDK_PROFILE = published[0]
else:
    ACP_SIGNIN_HINT = ""


def _profile():
    assert _SDK_PROFILE is not None, "SDK loader did not publish antigravity-acp"
    return _SDK_PROFILE


def _fake_args_value() -> str:
    """``ANTIGRAVITY_ACP_ARGS`` value that survives ``shlex.split`` on Windows too."""
    path = str(_FAKE).replace("\\", "/")
    if " " in path:
        path = shlex.quote(path)
    return f"{path} acp"


def _pid_alive(pid: int) -> bool:
    """True when the OS still has this pid. Windows needs tasklist: os.kill(pid, 0) kills."""
    if os.name == "nt":
        done = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            capture_output=True, text=True, timeout=30, check=False,
        )
        return str(pid) in (done.stdout or "")
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class _FakeAgy:
    """One isolated fake agent: its state dir, env overrides, and introspection."""

    _ENV_KEYS = _PARENT_ENV_KEYS

    def __init__(self, *, script=None, advertise=None, mode=None):
        self._tmp = tempfile.TemporaryDirectory(prefix="fake-agy-")
        self.state = Path(self._tmp.name)
        self._saved = {key: os.environ.get(key) for key in self._ENV_KEYS}
        os.environ["FAKE_AGY_STATE"] = str(self.state)
        os.environ["FAKE_AGY_MODE"] = mode or ""
        os.environ["FAKE_AGY_SCRIPT"] = json.dumps(script or [])
        os.environ["FAKE_AGY_ADVERTISE"] = json.dumps(advertise) if advertise is not None else ""
        os.environ["ANTIGRAVITY_ACP_COMMAND"] = sys.executable
        os.environ["ANTIGRAVITY_ACP_ARGS"] = _fake_args_value()

    @property
    def command(self) -> str:
        return sys.executable

    @property
    def args(self) -> list[str]:
        return [str(_FAKE), "acp"]

    def client(self, **kwargs):
        # The profile comes from the SDK loader: command/args resolve through its
        # declared-env services and the child env through the bound host.
        return _profile().create_client(**kwargs)

    def stop(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    # ── introspection ────────────────────────────────────────────────
    def received_frames(self) -> list[dict]:
        path = self.state / "frames.jsonl"
        if not path.is_file():
            return []
        frames = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    frames.append(json.loads(line))
                except Exception:
                    frames.append({"raw": line})
        return frames

    def last_permission_answer(self) -> str:
        path = self.state / "permission_answer.txt"
        return path.read_text(encoding="utf-8").strip() if path.is_file() else ""

    def child_env(self) -> dict:
        path = self.state / "env.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    def live_children(self) -> list[int]:
        pids = self.state / "pids"
        if not pids.is_dir():
            return []
        alive = []
        for entry in pids.iterdir():
            try:
                pid = int(entry.name)
            except ValueError:
                continue
            if _pid_alive(pid):
                alive.append(pid)
        return alive


# ── Task 3: guarded registration ──────────────────────────────────────
def test_plugin_exports_sdk_declaration_without_legacy_register():
    """The package publishes through the public Python SDK, not a legacy ``register(ctx)``."""
    from hermes_cli.plugin_sdk.model_publish import publish_profiles

    mod = _load_repo_package("sdk_declaration_probe")
    assert getattr(mod, "register", None) is None
    published = []
    publish_profiles(mod, published.append)
    assert [profile.name for profile in published] == ["antigravity-acp"]
    assert published[0].aliases == ("agy-acp",)
    assert published[0].services is not None


def test_bridge_declares_locked_agent_workspace_file():
    """Bridge mode ships a locked Antigravity agent in the workspace and selects it by name."""
    if not _ACP_AVAILABLE:
        return
    profile = _profile()
    options = profile.acp_options
    if not hasattr(options, "bridge_workspace_files"):
        assert profile.process_args == ("acp",)
        return
    assert profile.process_args == ("acp", "--agent", "hermes-bridge")
    files = dict(options.bridge_workspace_files)
    path = ".agents/agents/hermes-bridge/agent.md"
    assert path in files
    doc = files[path]
    assert "name: hermes-bridge" in doc
    assert "mainAgent: true" in doc
    assert "subagent: false" in doc
    assert "inheritMcp: false" in doc
    assert "tools: []" in doc


def test_acp_provider_id_resolves_after_normal_registration():
    assert _ACP_AVAILABLE, "Hermes core test environment must provide hermes_sdk"
    acp_profile = get_provider_profile("antigravity-acp")
    assert acp_profile is not None
    assert acp_profile is _profile()
    assert acp_profile.name == "antigravity-acp"
    assert "agy-acp" in acp_profile.aliases
    assert get_provider_profile("agy-acp") is acp_profile


def test_create_client_accepts_client_kwargs():
    if not _ACP_AVAILABLE:
        return
    client = _profile().create_client(acp_command="/opt/fake/agy", acp_args=["acp"])
    assert client is not None
    assert client._acp_command == "/opt/fake/agy"
    assert client._acp_args == ["acp"]
    assert client.label == "Antigravity ACP"
    assert client.base_url == "acp://antigravity-acp"


# ── Task 4: model catalogue through discover_models ───────────────────
def test_discover_models_returns_acp_ids_without_placeholder():
    if not _ACP_AVAILABLE:
        return
    fake = _FakeAgy(advertise=[
        {"modelId": "gemini-3.8-flash-tiered"},
        {"modelId": "claude-opus-5-5-disabled", "_meta": {"disabled": True}},
    ])
    try:
        rows = _profile().discover_models()
    finally:
        fake.stop()
    assert [row["id"] for row in rows] == ["gemini-3.8-flash-tiered"]
    assert "acp" not in {row["id"] for row in rows}


def test_fetch_models_returns_acp_ids_for_picker():
    if not _ACP_AVAILABLE:
        return
    fake = _FakeAgy(advertise=[
        {"modelId": "gemini-3.8-flash-tiered"},
        {"modelId": "claude-opus-5-5-disabled", "_meta": {"disabled": True}},
    ])
    try:
        assert _profile().fetch_models() == ["gemini-3.8-flash-tiered"]
    finally:
        fake.stop()


def test_fetch_models_is_wired_into_hermes_picker():
    if not _ACP_AVAILABLE:
        return
    from hermes_cli.models import provider_model_ids

    fake = _FakeAgy(advertise=[
        {"modelId": "gemini-3.8-flash-tiered"},
        {"modelId": "claude-opus-5-5-disabled", "_meta": {"disabled": True}},
    ])
    try:
        assert provider_model_ids("antigravity-acp", force_refresh=True) == [
            "gemini-3.8-flash-tiered"
        ]
    finally:
        fake.stop()


def test_static_and_fallback_models_are_empty():
    if not _ACP_AVAILABLE:
        return
    profile = _profile()
    assert tuple(profile.static_models) == ()
    assert tuple(profile.fallback_models) == ()
    assert profile.supports_model_listing is False


# ── Task 5: turn lifecycle ────────────────────────────────────────────
def test_hang_raises_timeout_and_reaps_child():
    if not _ACP_AVAILABLE:
        return
    fake = _FakeAgy(script=[{"op": "hang"}])
    client = fake.client()
    try:
        try:
            client.chat.completions.create(
                model="fake-model-a",
                messages=[{"role": "user", "content": "hi"}],
                timeout=0.5,
            )
        except TimeoutError:
            pass
        else:
            raise AssertionError("expected TimeoutError")
        assert client._active_processes == set()
        assert fake.live_children() == []
    finally:
        fake.stop()


def test_close_interrupts_a_live_session():
    if not _ACP_AVAILABLE:
        return
    fake = _FakeAgy(script=[{"op": "hang"}])
    client = fake.client()
    outcome: dict = {}

    def run() -> None:
        try:
            client.chat.completions.create(
                model="fake-model-a",
                messages=[{"role": "user", "content": "hi"}],
                timeout=30,
            )
        except BaseException as exc:  # close() must unblock the turn
            outcome["error"] = exc

    thread = threading.Thread(target=run, daemon=True)
    try:
        thread.start()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and not fake.live_children():
            time.sleep(0.02)
        assert fake.live_children(), "fake child never started"
        client.close()
        thread.join(timeout=20)
        assert not thread.is_alive(), "close() did not unblock the live session"
        assert fake.live_children() == [], "child survived close()"
        assert "error" in outcome
    finally:
        fake.stop()


def test_normal_turn_returns_reply():
    if not _ACP_AVAILABLE:
        return
    fake = _FakeAgy(script=[
        {"op": "chunk", "text": "hel"},
        {"op": "chunk", "text": "lo"},
        {"op": "result", "stopReason": "end_turn"},
    ])
    client = fake.client()
    try:
        response = client.chat.completions.create(
            model="fake-model-a",
            messages=[{"role": "user", "content": "hi"}],
            timeout=15,
        )
    finally:
        fake.stop()
    assert response.choices[0].message.content == "hello"
    assert response.choices[0].finish_reason == "stop"


def test_hermes_tool_bridge_round_trip():
    """The core's text bridge turns `<tool_call>` output into Hermes tool_calls."""
    if not _ACP_AVAILABLE:
        return
    arguments = json.dumps({"path": "/tmp/relay-test.txt", "content": "OK"})
    payload = {
        "id": "call_bridge_1",
        "type": "function",
        "function": {"name": "write_file", "arguments": arguments},
    }
    reply_text = (
        "before"
        f"<tool_call>{json.dumps(payload)}</tool_call>"
        "after"
    )
    fake = _FakeAgy(script=[
        {"op": "chunk", "text": reply_text},
        {"op": "result", "stopReason": "end_turn"},
    ])
    client = fake.client()
    tools = [{
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write a file",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                "required": ["path", "content"],
            },
        },
    }]
    try:
        response = client.chat.completions.create(
            model="fake-model-a",
            messages=[{"role": "user", "content": "create /tmp/relay-test.txt"}],
            tools=tools,
            timeout=15,
        )
        frames = fake.received_frames()
    finally:
        fake.stop()

    message = response.choices[0].message
    assert response.choices[0].finish_reason == "tool_calls"
    assert len(message.tool_calls) == 1
    call = message.tool_calls[0]
    assert call.function.name == "write_file"
    assert json.loads(call.function.arguments) == {
        "path": "/tmp/relay-test.txt",
        "content": "OK",
    }
    assert "before" in (message.content or "")
    assert "after" in (message.content or "")
    prompts = [frame for frame in frames if frame.get("method") == "session/prompt"]
    assert prompts, "no session/prompt reached the fake agy"
    assert "write_file" in json.dumps(prompts[-1])


# ── Task 6: env hygiene + auth surface ────────────────────────────────
def test_agy_child_env_excludes_plugin_secrets():
    if not _ACP_AVAILABLE:
        return
    fake = _FakeAgy(script=[{"op": "chunk", "text": "ok"}, {"op": "result"}])
    saved = {}
    for key, value in (
        ("ANTIGRAVITY_CLIENT_SECRET", "secret-marker-value-123456"),
        ("ANTIGRAVITY_ACP_PROBE", "1"),
    ):
        saved[key] = os.environ.get(key)
        os.environ[key] = value
    client = fake.client()
    try:
        client.chat.completions.create(
            model="fake-model-a",
            messages=[{"role": "user", "content": "hi"}],
            timeout=15,
        )
        env = fake.child_env()
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        fake.stop()
    assert env, "child env was not recorded"
    assert "ANTIGRAVITY_CLIENT_SECRET" not in env
    assert "ANTIGRAVITY_ACP_PROBE" not in env, "undeclared env leaked into the ACP child"


def test_auth_add_antigravity_acp_explains_signin_without_pool_row():
    if not _ACP_AVAILABLE:
        return
    from agent.credential_pool import load_pool
    import hermes_cli.auth as core_auth
    import hermes_cli.auth_commands as auth_commands

    sync = getattr(core_auth, "sync_plugin_provider_registry", None)
    if callable(sync):
        sync()
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        auth_commands.auth_add_command(argparse.Namespace(provider="antigravity-acp"))
    output = buffer.getvalue()
    assert "agy" in output
    assert "ships no auth_handler" not in output
    assert load_pool("antigravity-acp").entries() == []


def test_setup_status_reports_missing_command():
    if not _ACP_AVAILABLE:
        return
    saved = os.environ.get("ANTIGRAVITY_ACP_COMMAND")
    os.environ["ANTIGRAVITY_ACP_COMMAND"] = "/nonexistent/agy-xyz"
    try:
        status = _profile().setup_status()
    finally:
        if saved is None:
            os.environ.pop("ANTIGRAVITY_ACP_COMMAND", None)
        else:
            os.environ["ANTIGRAVITY_ACP_COMMAND"] = saved
    assert status["available"] is False
    assert status["logged_in"] is False
    assert status["login_command"] is None


def test_setup_status_reports_signed_in_cli():
    if not _ACP_AVAILABLE:
        return
    fake = _FakeAgy(script=[{"op": "result"}])
    try:
        status = _profile().setup_status()
    finally:
        fake.stop()
    assert status["available"] is True
    assert status["logged_in"] is True
    assert status["detail"].startswith("Antigravity CLI signed in")


def test_early_exit_error_maps_signed_out_stderr():
    if not _ACP_AVAILABLE:
        return
    client = _profile().create_client(acp_command="agy", acp_args=["acp"])
    assert ACP_SIGNIN_HINT in (client.early_exit_error("Error: not logged in") or "")
    assert client.early_exit_error("segfault: core dumped") is None
