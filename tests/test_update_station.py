"""Tests for tools/update_station.py.

Covers capability-driven defaults, supervised-gateway refusal, working-tree
cleanliness (.agents/ preserved), remote matching, strict UpdateLock ordering,
failure recovery, dry-run isolation, and a live UpdateLock fence check against
the paired Hermes core inside a throwaway HERMES_HOME.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "update_station.py"
CORE_SHA = "30df7891e38428a90dbe47335fbdb431c973c5b6"
PLUGIN_SHA = "119698f880f060375da2675d62745b0d5940c627"


def _load_module():
    if not SCRIPT.is_file():
        raise AssertionError(f"missing station updater script: {SCRIPT}")
    spec = importlib.util.spec_from_file_location("update_station_under_test", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _completed(argv: list[str], *, returncode: int = 0, stdout: str = "", stderr: str = ""):
    return subprocess.CompletedProcess(argv, returncode, stdout, stderr)


class _FakeLock:
    def __init__(self, events: list[str], *, allow: bool = True, holder_text: str = "pid=999"):
        self._events = events
        self._allow = allow
        self.acquired = False
        self.holder = None if allow else holder_text

    def acquire(self) -> bool:
        self._events.append("lock.acquire")
        if self._allow:
            self.acquired = True
            return True
        return False

    def release(self) -> None:
        self._events.append("lock.release")
        self.acquired = False


def test_load_defaults_reads_capabilities_and_git_head():
    mod = _load_module()
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / "capabilities.json").write_text(
            json.dumps({
                "paired_core": {
                    "repository": "zeyxx/hermes-agent",
                    "branch": "talaria/dev",
                    "commit": CORE_SHA,
                }
            }),
            encoding="utf-8",
        )

        def fake_run(argv: list[str]) -> subprocess.CompletedProcess[str]:
            assert argv[:3] == ["git", "-C", str(repo)]
            assert argv[3:] == ["rev-parse", "HEAD"]
            return _completed(argv, stdout=f"{PLUGIN_SHA}\n")

        core_repo, core_ref, plugin_ref = mod.load_defaults(repo, runner=fake_run)
        assert core_repo == "zeyxx/hermes-agent"
        assert core_ref == CORE_SHA
        assert plugin_ref == PLUGIN_SHA


def test_refuses_running_inside_supervised_gateway():
    mod = _load_module()
    try:
        mod.assert_not_inside_gateway({"HERMES_SUPERVISED_CHILD": "1"})
    except mod.StationUpdateError as exc:
        assert "external terminal" in str(exc).lower()
    else:
        raise AssertionError("expected StationUpdateError inside supervised gateway")

    mod.assert_not_inside_gateway({"HERMES_SUPERVISED_CHILD": "0"})
    mod.assert_not_inside_gateway({})


def test_assert_core_clean_allows_agents_and_rejects_dirty_entries():
    mod = _load_module()
    core = Path("/tmp/fake-core")

    def clean_with_agents(argv: list[str]) -> subprocess.CompletedProcess[str]:
        return _completed(argv, stdout="?? .agents/\n?? __pycache__/\n")

    mod.assert_core_clean(core, runner=clean_with_agents)

    def dirty_tracked(argv: list[str]) -> subprocess.CompletedProcess[str]:
        return _completed(argv, stdout="?? .agents/\n M hermes_cli/gateway.py\n")

    try:
        mod.assert_core_clean(core, runner=dirty_tracked)
    except mod.StationUpdateError as exc:
        assert "hermes_cli/gateway.py" in str(exc)
    else:
        raise AssertionError("expected dirty tracked file to be rejected")

    def dirty_untracked(argv: list[str]) -> subprocess.CompletedProcess[str]:
        return _completed(argv, stdout="?? stray.txt\n")

    try:
        mod.assert_core_clean(core, runner=dirty_untracked)
    except mod.StationUpdateError as exc:
        assert "stray.txt" in str(exc)
    else:
        raise AssertionError("expected unexpected untracked file to be rejected")


def test_resolve_core_remote_matches_https_and_ssh_urls():
    mod = _load_module()
    core = Path("/tmp/fake-core")
    remotes = (
        "origin\thttps://github.com/NousResearch/hermes-agent.git (fetch)\n"
        "origin\thttps://github.com/NousResearch/hermes-agent.git (push)\n"
        "fork\thttps://github.com/zeyxx/hermes-agent.git (fetch)\n"
        "fork\thttps://github.com/zeyxx/hermes-agent.git (push)\n"
    )
    assert mod.resolve_core_remote(
        core, "zeyxx/hermes-agent", runner=lambda argv: _completed(argv, stdout=remotes)
    ) == "fork"

    ssh_remotes = "talaria\tgit@github.com:zeyxx/hermes-agent.git (fetch)\n"
    assert mod.resolve_core_remote(
        core, "zeyxx/hermes-agent", runner=lambda argv: _completed(argv, stdout=ssh_remotes)
    ) == "talaria"

    try:
        mod.resolve_core_remote(
            core, "zeyxx/hermes-agent",
            runner=lambda argv: _completed(argv, stdout="origin\thttps://github.com/other/repo.git (fetch)\n"),
        )
    except mod.StationUpdateError as exc:
        assert "zeyxx/hermes-agent" in str(exc)
    else:
        raise AssertionError("expected missing remote to fail")


def test_run_update_strict_order_acquire_stop_switch_install_release_start():
    mod = _load_module()
    events: list[str] = []

    with tempfile.TemporaryDirectory() as tmp:
        hermes_home = Path(tmp)
        core_dir = hermes_home / "hermes-agent"
        plugin_dir = hermes_home / "plugins" / "antigravity"
        core_dir.mkdir(parents=True)
        plugin_dir.mkdir(parents=True)

        def fake_run(argv: list[str]) -> subprocess.CompletedProcess[str]:
            if argv[:3] == ["git", "-C", str(core_dir)]:
                sub = argv[3:]
                if sub[:2] == ["status", "--porcelain=v1"]:
                    return _completed(argv, stdout="?? .agents/\n")
                if sub[:2] == ["cat-file", "-e"]:
                    return _completed(argv, returncode=1)  # force fetch path
                if sub == ["remote", "-v"]:
                    return _completed(argv, stdout="fork\thttps://github.com/zeyxx/hermes-agent.git (fetch)\n")
                if sub[0] == "fetch":
                    events.append("git.fetch")
                    return _completed(argv)
                if sub[0] == "switch":
                    events.append("git.switch")
                    assert sub == ["switch", "-C", f"install/antigravity-{CORE_SHA[:8]}", CORE_SHA]
                    return _completed(argv)
                if sub == ["rev-parse", "HEAD"]:
                    return _completed(argv, stdout=f"{CORE_SHA}\n")
            if argv[:3] == ["git", "-C", str(plugin_dir)] and argv[3:] == ["rev-parse", "HEAD"]:
                return _completed(argv, stdout=f"{PLUGIN_SHA}\n")
            if argv == ["hermes", "gateway", "stop"]:
                events.append("gateway.stop")
                return _completed(argv)
            if argv[:3] == ["hermes", "plugins", "install"]:
                events.append("plugins.install")
                assert "--force" in argv and "--ref" in argv and PLUGIN_SHA in argv and "--yes-deps" in argv
                return _completed(argv)
            if argv == ["hermes", "gateway", "start"]:
                events.append("gateway.start")
                return _completed(argv)
            if argv == ["hermes", "gateway", "service-status", "--json"]:
                events.append("gateway.status")
                return _completed(argv, stdout='{"state": "running"}\n')
            raise AssertionError(f"unexpected command: {argv}")

        fake_lock = _FakeLock(events)
        result = mod.run_update(
            core_ref=CORE_SHA,
            plugin_ref=PLUGIN_SHA,
            core_repo="zeyxx/hermes-agent",
            hermes_home=hermes_home,
            env={},
            runner=fake_run,
            lock_factory=lambda _home, _core: (fake_lock, lambda h: str(h)),
        )
        assert result["core_sha"] == CORE_SHA
        assert result["plugin_sha"] == PLUGIN_SHA
        assert events == [
            "lock.acquire",
            "git.fetch",
            "gateway.stop",
            "git.switch",
            "plugins.install",
            "lock.release",
            "gateway.start",
            "gateway.status",
        ]


def test_run_update_releases_lock_and_restarts_gateway_on_install_failure():
    mod = _load_module()
    events: list[str] = []

    with tempfile.TemporaryDirectory() as tmp:
        hermes_home = Path(tmp)
        core_dir = hermes_home / "hermes-agent"
        core_dir.mkdir(parents=True)

        def fake_run(argv: list[str]) -> subprocess.CompletedProcess[str]:
            if argv[:3] == ["git", "-C", str(core_dir)]:
                if argv[3] == "status":
                    return _completed(argv, stdout="")
                if argv[3] == "cat-file":
                    return _completed(argv, returncode=0)
                if argv[3] == "switch":
                    events.append("git.switch")
                    return _completed(argv)
            if argv == ["hermes", "gateway", "stop"]:
                events.append("gateway.stop")
                return _completed(argv)
            if argv[:3] == ["hermes", "plugins", "install"]:
                events.append("plugins.install")
                return _completed(argv, returncode=1, stderr="plugin install boom")
            if argv == ["hermes", "gateway", "start"]:
                events.append("gateway.start")
                return _completed(argv)
            raise AssertionError(f"unexpected command: {argv}")

        fake_lock = _FakeLock(events)
        try:
            mod.run_update(
                core_ref=CORE_SHA,
                plugin_ref=PLUGIN_SHA,
                core_repo="zeyxx/hermes-agent",
                hermes_home=hermes_home,
                env={},
                runner=fake_run,
                lock_factory=lambda _home, _core: (fake_lock, lambda h: str(h)),
            )
        except mod.StationUpdateError as exc:
            assert "plugin install boom" in str(exc) or "plugins install" in str(exc)
        else:
            raise AssertionError("expected StationUpdateError when plugins install fails")

        assert events == [
            "lock.acquire",
            "gateway.stop",
            "git.switch",
            "plugins.install",
            "lock.release",
            "gateway.start",
        ]


def test_run_update_refuses_when_lock_is_held():
    mod = _load_module()
    events: list[str] = []

    with tempfile.TemporaryDirectory() as tmp:
        hermes_home = Path(tmp)
        core_dir = hermes_home / "hermes-agent"
        core_dir.mkdir(parents=True)

        def fake_run(argv: list[str]) -> subprocess.CompletedProcess[str]:
            if argv[:3] == ["git", "-C", str(core_dir)] and argv[3] in {"status", "cat-file"}:
                return _completed(argv, stdout="")
            raise AssertionError(f"must not mutate while lock is held: {argv}")

        busy_lock = _FakeLock(events, allow=False, holder_text="pid=4242")
        try:
            mod.run_update(
                core_ref=CORE_SHA,
                plugin_ref=PLUGIN_SHA,
                core_repo="zeyxx/hermes-agent",
                hermes_home=hermes_home,
                env={},
                runner=fake_run,
                lock_factory=lambda _home, _core: (busy_lock, lambda h: f"holder({h})"),
            )
        except mod.StationUpdateError as exc:
            assert "holder(pid=4242)" in str(exc)
        else:
            raise AssertionError("expected StationUpdateError when update lock is held")

        assert events == ["lock.acquire"]


def test_dry_run_makes_no_mutations_and_skips_lock():
    mod = _load_module()
    lock_called = False

    with tempfile.TemporaryDirectory() as tmp:
        hermes_home = Path(tmp)
        core_dir = hermes_home / "hermes-agent"
        core_dir.mkdir(parents=True)

        def fake_run(argv: list[str]) -> subprocess.CompletedProcess[str]:
            if argv[:3] == ["git", "-C", str(core_dir)] and argv[3] == "status":
                return _completed(argv, stdout="?? .agents/\n")
            if argv[:3] == ["git", "-C", str(core_dir)] and argv[3] == "cat-file":
                return _completed(argv, returncode=0)
            raise AssertionError(f"dry-run must not run mutating command: {argv}")

        def fail_lock(_home, _core):
            nonlocal lock_called
            lock_called = True
            raise AssertionError("dry-run must not acquire lock")

        result = mod.run_update(
            core_ref=CORE_SHA,
            plugin_ref=PLUGIN_SHA,
            core_repo="zeyxx/hermes-agent",
            hermes_home=hermes_home,
            dry_run=True,
            env={"HERMES_SUPERVISED_CHILD": "1"},
            runner=fake_run,
            lock_factory=fail_lock,
        )
        assert not lock_called
        assert result["dry_run"] is True
        assert result["branch"] == f"install/antigravity-{CORE_SHA[:8]}"
        assert any(cmd[:3] == ["hermes", "plugins", "install"] for cmd in result["commands"])


def test_real_update_lock_fences_and_clears_hermetic_home():
    """Prove UpdateMarkerLock interoperates with the real paired core fence."""
    mod = _load_module()
    hermes_core = Path(os.environ.get("HERMES_CORE") or (Path.home() / ".hermes" / "hermes-agent"))
    assert (hermes_core / "hermes_cli" / "update_lock.py").is_file(), f"missing paired core at {hermes_core}"

    with tempfile.TemporaryDirectory() as tmp:
        hermes_home = Path(tmp)
        core_dir = hermes_home / "hermes-agent"
        (core_dir / ".git").mkdir(parents=True)
        marker_path = hermes_home / ".hermes-update-in-progress"
        observed: dict[str, object] = {}

        if str(hermes_core) not in sys.path:
            sys.path.insert(0, str(hermes_core))
        from hermes_cli import gateway_runtime, update_lock

        def fake_run(argv: list[str]) -> subprocess.CompletedProcess[str]:
            if argv[:3] == ["git", "-C", str(core_dir)] and argv[3] in {"status", "cat-file"}:
                return _completed(argv, stdout="")
            if argv == ["hermes", "gateway", "stop"]:
                observed["marker_during_stop"] = marker_path.exists()
                observed["verdict_during_stop"] = update_lock.judge_marker(marker_path.read_bytes())[0]
                observed["fenced_during_stop"] = gateway_runtime._update_fenced([hermes_home])
                return _completed(argv)
            if argv[:3] == ["git", "-C", str(core_dir)] and argv[3] == "switch":
                return _completed(argv)
            if argv[:3] == ["hermes", "plugins", "install"]:
                observed["marker_during_install"] = marker_path.exists()
                observed["fenced_during_install"] = gateway_runtime._update_fenced([hermes_home])
                return _completed(argv)
            if argv == ["hermes", "gateway", "start"]:
                observed["marker_during_start"] = marker_path.exists()
                observed["fenced_during_start"] = gateway_runtime._update_fenced([hermes_home])
                return _completed(argv)
            if argv == ["hermes", "gateway", "service-status", "--json"]:
                return _completed(argv, stdout='{"state": "running"}\n')
            if argv[-2:] == ["rev-parse", "HEAD"]:
                return _completed(argv, stdout=f"{CORE_SHA}\n")
            raise AssertionError(f"unexpected command: {argv}")

        # Uses the real default_lock_factory (UpdateMarkerLock) with zero private imports in tool
        mod.run_update(
            core_ref=CORE_SHA,
            plugin_ref=PLUGIN_SHA,
            core_repo="zeyxx/hermes-agent",
            hermes_home=hermes_home,
            env={},
            runner=fake_run,
        )

        assert observed == {
            "marker_during_stop": True,
            "verdict_during_stop": "ours",
            "fenced_during_stop": True,
            "marker_during_install": True,
            "fenced_during_install": True,
            "marker_during_start": False,
            "fenced_during_start": False,
        }, f"unexpected fence states: {observed}"
        assert not marker_path.exists(), f"marker still exists: {marker_path.read_bytes()!r}"


def test_marker_lock_refuses_live_holder_and_reclaims_stale_marker():
    mod = _load_module()
    with tempfile.TemporaryDirectory() as tmp:
        marker = Path(tmp) / mod.MARKER_NAME

        # Live holder (our own current PID, fresh timestamp) must block acquisition
        marker.write_text(f"{os.getpid()}\n{int(mod.time.time())}\n", encoding="utf-8")
        contender = mod.UpdateMarkerLock(marker)
        assert contender.acquire() is False, f"expected refusal, holder={contender.holder!r}"
        assert contender.holder and str(os.getpid()) in contender.holder, f"unexpected holder={contender.holder!r}"

        # Stale marker (ancient timestamp) must be reclaimed cleanly
        marker.write_text("999999\n1000\n", encoding="utf-8")
        lock = mod.UpdateMarkerLock(marker)
        assert lock.acquire() is True, f"expected stale reclaim, holder={lock.holder!r}"
        assert marker.exists(), "marker missing after acquire"
        lock.release()
        assert not marker.exists(), "marker still present after release"
