#!/usr/bin/env python3
"""Update a fork-aligned local Hermes station install from capabilities.json.

Coordinates the paired core checkout switch and pinned plugin reinstall under
Hermes's cross-process update fence (``<HERMES_HOME>/.hermes-update-in-progress``)
so Hermes Desktop does not auto-restart the gateway mid-update. Uses only the
Python standard library and zero private Hermes core imports.

    python3 tools/update_station.py --dry-run
    python3 tools/update_station.py
    python3 tools/update_station.py --core-ref <sha> --plugin-ref <sha>
"""

from __future__ import annotations

import argparse
import calendar
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from contextlib import suppress
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
PLUGIN_REPO_URL = "https://github.com/zeyxx/hermes-antigravity.git"
MARKER_NAME = ".hermes-update-in-progress"
MARKER_MAX_AGE_SECONDS = 3600
_FILETIME_UNIX_EPOCH = 116444736000000000
_HEX40_RE = re.compile(r"^[0-9a-fA-F]{40}$")
_ALLOWED_UNTRACKED_PREFIXES = (".agents", "__pycache__")

Runner = Callable[[list[str]], subprocess.CompletedProcess[str]]
LockFactory = Callable[[Path, Path], tuple[Any, Callable[[Any], str]]]


class StationUpdateError(RuntimeError):
    """Raised when a station update precondition or command fails."""


def _windows_kernel32():
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.GetProcessTimes.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
    ]
    kernel32.GetProcessTimes.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    return kernel32


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        from ctypes import wintypes

        kernel32 = _windows_kernel32()
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return ctypes.get_last_error() == 5  # ERROR_ACCESS_DENIED -> alive
        try:
            code = wintypes.DWORD(0)
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _process_create_time(pid: int) -> float | None:
    """Process start time in Unix seconds (stdlib, matching Hermes v2 markers)."""
    try:
        if sys.platform == "win32":
            from ctypes import wintypes

            kernel32 = _windows_kernel32()
            handle = kernel32.OpenProcess(0x1000, False, pid)
            if not handle:
                return None
            try:
                times = [wintypes.FILETIME() for _ in range(4)]
                if not kernel32.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
                    return None
                ticks = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
                return (ticks - _FILETIME_UNIX_EPOCH) / 1e7
            finally:
                kernel32.CloseHandle(handle)
        if os.path.isdir("/proc"):
            stat = Path(f"/proc/{pid}/stat").read_bytes()
            start_ticks = int(stat[stat.rindex(b")") + 2 :].split()[19])
            with open("/proc/stat", "rb") as fh:
                btime = next(int(line.split()[1]) for line in fh if line.startswith(b"btime "))
            return btime + start_ticks / os.sysconf("SC_CLK_TCK")
        out = subprocess.run(
            ["ps", "-o", "lstart=", "-p", str(pid)],
            capture_output=True, text=True, timeout=5, check=False,
            env={"PATH": os.environ.get("PATH") or "/bin:/usr/bin", "LC_ALL": "C", "TZ": "UTC0"},
        ).stdout.strip()
        if not out:
            return None
        return float(calendar.timegm(time.strptime(" ".join(out.split()), "%a %b %d %H:%M:%S %Y")))
    except (OSError, ValueError, IndexError, StopIteration, subprocess.SubprocessError, AttributeError):
        return None


def _parse_marker_owner(raw: bytes) -> tuple[int, int] | None:
    """Parse v1/v2 Hermes update marker lines 1-2: ``<pid>\\n<started_at>\\n``."""
    lines = [
        line.removesuffix("\r").strip(" \t")
        for line in raw.decode("utf-8", errors="replace").removeprefix("\ufeff").split("\n")
    ]
    if len(lines) < 2 or not lines[0].isdigit() or not lines[1].isdigit():
        return None
    return int(lines[0]), int(lines[1])


class UpdateMarkerLock:
    """Stdlib implementation of Hermes's ``.hermes-update-in-progress`` fence.

    Writes the cross-process v1 marker format (``<pid>\\n<unix_ts>\\n``) read by
    Hermes Desktop and ``gateway_runtime._update_fenced`` via exclusive create,
    refusing whenever a live holder already owns the marker.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self.acquired = False
        self.holder: str | None = None
        self._body: bytes | None = None

    def _publish_exclusive(self, body: bytes) -> bool:
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
        try:
            fd = os.open(self.path, flags, 0o644)
        except FileExistsError:
            return False
        try:
            os.write(fd, body)
        finally:
            os.close(fd)
        return True

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        pid = os.getpid()
        ct = _process_create_time(pid)
        ct_line = f"ct:{ct:.3f}\n" if ct is not None else ""
        body = f"{pid}\n{int(time.time())}\n{ct_line}".encode()
        for _ in range(2):
            if self._publish_exclusive(body):
                self._body = body
                self.acquired = True
                self.holder = None
                return True
            try:
                existing = self.path.read_bytes()
            except FileNotFoundError:
                continue
            except OSError as exc:
                self.holder = f"unreadable marker ({exc})"
                return False
            parsed = _parse_marker_owner(existing)
            if parsed is not None:
                pid, started_at = parsed
                age = max(0.0, time.time() - started_at)
                if age <= MARKER_MAX_AGE_SECONDS and _pid_alive(pid):
                    self.holder = f"pid={pid} (age {int(age)}s)"
                    return False
            with suppress(FileNotFoundError):
                self.path.unlink()
        self.holder = "concurrent contender"
        return False

    def release(self) -> None:
        if not self.acquired or self._body is None:
            return
        try:
            if self.path.read_bytes() == self._body:
                self.path.unlink()
        except OSError:
            pass
        finally:
            self.acquired = False
            self._body = None


def default_runner(argv: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, check=False)


def _format_failure(argv: list[str], proc: subprocess.CompletedProcess[str]) -> str:
    detail = (proc.stderr or proc.stdout or "").strip()
    cmd = " ".join(argv)
    return f"command failed (exit {proc.returncode}): {cmd}" + (f"\n{detail}" if detail else "")


def _run_checked(argv: list[str], runner: Runner) -> subprocess.CompletedProcess[str]:
    proc = runner(argv)
    if proc.returncode != 0:
        raise StationUpdateError(_format_failure(argv, proc))
    return proc


def _is_hex40(value: str) -> bool:
    return bool(_HEX40_RE.match(value))


def load_defaults(repo_root: Path = ROOT, *, runner: Runner | None = None) -> tuple[str, str, str]:
    """Read paired core repo/commit from capabilities.json and resolve plugin HEAD."""
    run = runner or default_runner
    cap_path = repo_root / "capabilities.json"
    if not cap_path.is_file():
        raise StationUpdateError(f"missing capability declaration: {cap_path}")
    doc = json.loads(cap_path.read_text(encoding="utf-8"))
    paired = doc.get("paired_core")
    if not isinstance(paired, dict):
        raise StationUpdateError(f"missing paired_core section in {cap_path}")
    core_repo = str(paired.get("repository") or "").strip()
    core_commit = str(paired.get("commit") or "").strip()
    if not core_repo or not _is_hex40(core_commit):
        raise StationUpdateError(f"invalid paired_core entry in {cap_path}")
    head_proc = _run_checked(["git", "-C", str(repo_root), "rev-parse", "HEAD"], run)
    plugin_commit = head_proc.stdout.strip()
    if not _is_hex40(plugin_commit):
        raise StationUpdateError(f"could not resolve 40-char plugin HEAD in {repo_root}")
    return core_repo, core_commit, plugin_commit


def assert_not_inside_gateway(env: Mapping[str, str] | None = None) -> None:
    """Refuse to stop the gateway from inside a supervised gateway session."""
    source = os.environ if env is None else env
    if source.get("HERMES_SUPERVISED_CHILD") == "1":
        raise StationUpdateError(
            "Refusing to stop the gateway from inside a supervised gateway session; "
            "run this script from an external terminal."
        )


def _is_allowed_untracked(path_text: str) -> bool:
    normalized = path_text.strip().strip('"').replace("\\", "/").rstrip("/")
    return any(
        normalized == prefix or normalized.startswith(f"{prefix}/")
        for prefix in _ALLOWED_UNTRACKED_PREFIXES
    )


def assert_core_clean(core_dir: Path, *, runner: Runner | None = None) -> None:
    """Require a clean core checkout, tolerating only untracked .agents/ and __pycache__/."""
    run = runner or default_runner
    proc = _run_checked(
        ["git", "-C", str(core_dir), "status", "--porcelain=v1", "--untracked-files=normal"],
        run,
    )
    dirty: list[str] = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        if line.startswith("?? ") and _is_allowed_untracked(line[3:]):
            continue
        dirty.append(line)
    if dirty:
        preview = "; ".join(dirty[:5])
        raise StationUpdateError(f"core checkout is dirty ({core_dir}): {preview}")


def resolve_core_remote(core_dir: Path, repo_slug: str, *, runner: Runner | None = None) -> str:
    """Find the git remote in core_dir matching owner/repo without printing URLs."""
    run = runner or default_runner
    proc = _run_checked(["git", "-C", str(core_dir), "remote", "-v"], run)
    target = repo_slug.strip("/").lower()
    pattern = re.compile(rf"[/:]{re.escape(target)}(?:\.git)?$", re.IGNORECASE)
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) < 3 or parts[-1] != "(fetch)":
            continue
        remote_name, url = parts[0], parts[1].rstrip("/")
        if pattern.search(url):
            return remote_name
    raise StationUpdateError(f"no git remote in {core_dir} matches {repo_slug}")


def default_lock_factory(hermes_home: Path, _core_dir: Path) -> tuple[UpdateMarkerLock, Callable[[Any], str]]:
    return UpdateMarkerLock(hermes_home / MARKER_NAME), str


def _read_head_if_git(repo_dir: Path, runner: Runner) -> str | None:
    if not repo_dir.is_dir():
        return None
    proc = runner(["git", "-C", str(repo_dir), "rev-parse", "HEAD"])
    return proc.stdout.strip() if proc.returncode == 0 else None


def run_update(
    *,
    core_ref: str,
    plugin_ref: str,
    core_repo: str,
    hermes_home: Path,
    dry_run: bool = False,
    hermes_bin: str = "hermes",
    plugin_repo_url: str = PLUGIN_REPO_URL,
    env: Mapping[str, str] | None = None,
    runner: Runner | None = None,
    lock_factory: LockFactory | None = None,
) -> dict[str, Any]:
    """Execute or preview the station update sequence under Hermes's update fence."""
    run = runner or default_runner
    if not _is_hex40(plugin_ref):
        raise StationUpdateError(f"plugin ref must be a 40-char commit SHA, got: {plugin_ref!r}")
    if not dry_run:
        assert_not_inside_gateway(env)

    core_dir = hermes_home / "hermes-agent"
    plugin_dir = hermes_home / "plugins" / "antigravity"
    if not core_dir.is_dir():
        raise StationUpdateError(f"Hermes core checkout not found: {core_dir}")

    assert_core_clean(core_dir, runner=run)
    has_commit = run(["git", "-C", str(core_dir), "cat-file", "-e", f"{core_ref}^{{commit}}"]).returncode == 0
    fetch_cmd: list[str] | None = None
    if not has_commit:
        remote = resolve_core_remote(core_dir, core_repo, runner=run)
        fetch_cmd = ["git", "-C", str(core_dir), "fetch", "--no-tags", remote, core_ref]

    branch = f"install/antigravity-{core_ref[:8]}"
    stop_cmd = [hermes_bin, "gateway", "stop"]
    switch_cmd = ["git", "-C", str(core_dir), "switch", "-C", branch, core_ref]
    install_cmd = [
        hermes_bin, "plugins", "install", plugin_repo_url,
        "--force", "--ref", plugin_ref, "--yes-deps",
    ]
    start_cmd = [hermes_bin, "gateway", "start"]
    status_cmd = [hermes_bin, "gateway", "service-status", "--json"]

    planned = [cmd for cmd in (fetch_cmd, stop_cmd, switch_cmd, install_cmd, start_cmd, status_cmd) if cmd]
    if dry_run:
        return {
            "dry_run": True,
            "hermes_home": str(hermes_home),
            "core_dir": str(core_dir),
            "core_ref": core_ref,
            "plugin_ref": plugin_ref,
            "branch": branch,
            "commands": planned,
        }

    make_lock = lock_factory or default_lock_factory
    lock, describe_holder = make_lock(hermes_home, core_dir)
    if not lock.acquire():
        holder_desc = describe_holder(lock.holder) if getattr(lock, "holder", None) else "unknown holder"
        raise StationUpdateError(f"another Hermes update holds the lock ({holder_desc})")

    stopped = False
    primary_error: BaseException | None = None
    try:
        if fetch_cmd is not None:
            _run_checked(fetch_cmd, run)
        _run_checked(stop_cmd, run)
        stopped = True
        _run_checked(switch_cmd, run)
        _run_checked(install_cmd, run)
    except BaseException as exc:
        primary_error = exc
        raise
    finally:
        lock.release()
        if stopped:
            start_proc = run(start_cmd)
            if start_proc.returncode != 0:
                msg = _format_failure(start_cmd, start_proc)
                if primary_error is None:
                    raise StationUpdateError(msg)
                print(f"warning: gateway restart also failed: {msg}", file=sys.stderr)

    status_proc = run(status_cmd)
    return {
        "dry_run": False,
        "branch": branch,
        "core_sha": _read_head_if_git(core_dir, run),
        "plugin_sha": _read_head_if_git(plugin_dir, run),
        "service_status": status_proc.stdout.strip() if status_proc.returncode == 0 else None,
        "service_status_exit": status_proc.returncode,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core-ref", help="Hermes core commit SHA (default: capabilities.json paired_core.commit)")
    parser.add_argument("--plugin-ref", help="40-char plugin commit SHA (default: git HEAD of this repo)")
    parser.add_argument(
        "--hermes-home",
        type=Path,
        default=Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes")),
        help="Target HERMES_HOME directory (default: $HERMES_HOME or ~/.hermes)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate and print resolved commands without mutating")
    args = parser.parse_args(argv)

    try:
        core_repo, default_core, default_plugin = load_defaults(ROOT)
        result = run_update(
            core_ref=args.core_ref or default_core,
            plugin_ref=args.plugin_ref or default_plugin,
            core_repo=core_repo,
            hermes_home=args.hermes_home.expanduser(),
            dry_run=args.dry_run,
            hermes_bin=shutil.which("hermes") or "hermes",
        )
    except StationUpdateError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
