#!/usr/bin/env python3
"""One-shot probe of the official Antigravity CLI over ACP (Agent Client Protocol).

    python3 tools/probe_agy_acp.py --dry-run        # prints the argv, spawns nothing
    python3 tools/probe_agy_acp.py --timeout 60     # live: initialize -> session/new -> session/prompt

Why: issue #61 asks which models, timings, permission behaviour and auth error code a Hermes
client would actually see. This tool measures those against `agy acp` and prints one JSON
object on stdout. It never reads the plugin's OAuth registry or the Hermes credential pool;
the only process it starts is the CLI named by --command.

Safety:
  * --dry-run starts nothing.
  * every captured string (stderr, error messages, argv) passes through _redact() first.
  * a permission request is answered the way Hermes answers it today:
    {"outcome": {"outcome": "cancelled"}}.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import re
import shlex
import signal
import subprocess
import sys
import threading
import time
from collections import deque

PROTOCOL_VERSION = 1
# Mirrors what agent/acp_client.py sends, so the CLI sees the same client shape it would
# under Hermes.
INITIALIZE_PARAMS = {
    "protocolVersion": PROTOCOL_VERSION,
    "clientCapabilities": {"fs": {"readTextFile": True, "writeTextFile": True}},
    "clientInfo": {"name": "hermes-agent", "title": "Hermes Agent", "version": "0.0.0"},
}
_STDERR_TAIL_LINES = 20
_CLIP = 300
_SECRET_NAME = re.compile(r"(TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|AUTH)", re.IGNORECASE)
_SECRET_SHAPES = (
    re.compile(r"sk-[A-Za-z0-9_\-]{6,}"),
    re.compile(r"ya29\.[A-Za-z0-9._\-]+"),
    re.compile(r"AIza[0-9A-Za-z_\-]{10,}"),
    re.compile(r"eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]*"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{10,}"),
)


def _redact(text: object, extra: tuple[str, ...] = ()) -> str:
    """Replace anything that looks like a credential. Pure; unit-tested."""
    out = str(text)
    for value in extra:
        if value:
            out = out.replace(value, "***")
    for name, value in os.environ.items():
        if value and len(value) >= 8 and _SECRET_NAME.search(name):
            out = out.replace(value, "***")
    for shape in _SECRET_SHAPES:
        out = shape.sub("***", out)
    return out


def _clip(text: object, limit: int = _CLIP) -> str:
    s = _redact(text).replace("\r", " ")
    return s if len(s) <= limit else s[:limit] + "..."


def parse_args_list(raw: str) -> list[str]:
    """`--args` takes a JSON array (exact, Windows-safe) or a shell-shaped string.

    shlex.split is POSIX-shaped and eats backslashes in an unquoted Windows path, so a JSON
    array is the form to use there.
    """
    raw = (raw or "").strip()
    if raw.startswith("["):
        loaded = json.loads(raw)
        if not isinstance(loaded, list) or not all(isinstance(x, str) for x in loaded):
            raise ValueError("--args JSON must be a list of strings")
        return list(loaded)
    return shlex.split(raw)


class _ProbeError(RuntimeError):
    pass


class _Timeout(_ProbeError):
    pass


class _AcpError(_ProbeError):
    def __init__(self, error: object) -> None:
        self.code = error.get("code") if isinstance(error, dict) else None
        super().__init__(error.get("message") if isinstance(error, dict) else str(error))


def _send(proc: subprocess.Popen[str], message: dict) -> None:
    assert proc.stdin is not None
    proc.stdin.write(json.dumps(message) + "\n")
    proc.stdin.flush()


def _model_entries(session: dict) -> list:
    raw_models = session.get("models")
    models = raw_models if isinstance(raw_models, dict) else {}
    entries = models.get("availableModels") or []
    if entries:
        return list(entries)
    for option in session.get("configOptions") or []:
        if isinstance(option, dict) and option.get("id") == "model":
            return list(option.get("options") or [])
    return []


def _entry_id(entry: object) -> str | None:
    if not isinstance(entry, dict):
        return None
    for key in ("modelId", "id", "value"):
        value = entry.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _entry_disabled(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    raw_meta = entry.get("_meta")
    meta = raw_meta if isinstance(raw_meta, dict) else {}
    return bool(entry.get("disabled") or meta.get("disabled"))


def cli_version(command: str) -> str | None:
    """First line of `<command> --version`, or None. Never raises."""
    try:
        done = subprocess.run(
            [command, "--version"], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    text = (done.stdout or "").strip().splitlines()
    return _clip(text[0], 80) if text else None


def _popen_kwargs() -> dict:
    """Put the spawned CLI in its own group so a timeout can kill its descendants too."""
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    return {"start_new_session": True}


def _stop_process_tree(proc: subprocess.Popen[str]) -> None:
    """Terminate the spawned CLI and every descendant (launchers can spawn children)."""
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
            capture_output=True, text=True, timeout=10, check=False,
        )
    else:
        for sig, grace in ((signal.SIGTERM, 2.0), (signal.SIGKILL, 5.0)):
            try:
                os.killpg(proc.pid, sig)
            except OSError:
                pass
            if sig == signal.SIGTERM and proc.poll() is not None:
                # leader exited; still signal the group once more (below), then move on
                time.sleep(0.1)
                continue
            try:
                proc.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=2)


def _pump_stdout(stream, inbox: queue.Queue) -> None:
    try:
        for line in stream or ():
            line = line.strip()
            if not line:
                continue
            try:
                inbox.put(json.loads(line))
            except Exception:
                inbox.put({"raw": line})
    finally:
        inbox.put(None)  # EOF sentinel


def _pump_stderr(stream, sink: deque) -> None:
    for line in stream or ():
        sink.append(line.rstrip("\n"))


def _permission_result(options: object, permission_answer: str) -> tuple[dict, str]:
    """Build the session/request_permission result for the configured policy.

    ``cancelled`` mirrors Hermes' ACPClient today (it answers cancelled
    unconditionally). ``allow`` selects the first allow-class option offered by
    the CLI, which bounds what a future client-side approval could do.
    """
    if permission_answer == "allow" and isinstance(options, list):
        for option in options:
            if not isinstance(option, dict):
                continue
            option_id = option.get("optionId")
            kind = str(option.get("kind") or "")
            if option_id and (kind.startswith("allow")
                              or "allow" in str(option_id).lower()):
                return (
                    {"outcome": {"outcome": "selected", "optionId": option_id}},
                    f"selected:{option_id}",
                )
    return {"outcome": {"outcome": "cancelled"}}, "cancelled"


def probe_live(
    argv: list[str], *, timeout: float, prompt_text: str, cwd: str,
    permission_answer: str = "cancelled",
) -> dict:
    report: dict = {
        "ok": False,
        "error": None,
        "argv": [_clip(a, 120) for a in argv],
        "agy_version": cli_version(argv[0]),
        "models": [],
        "models_disabled": 0,
        "init_ms": None,
        "session_ms": None,
        "ttft_ms": None,
        "turn_s": None,
        "stop_reason": None,
        "reply": "",
        "update_kinds": {},
        "update_keys": {},
        "tool_calls": [],
        "permission_requests": 0,
        "permission_answer": permission_answer,
        "auth_error_code": None,
        "exit_code": None,
        "stderr_excerpt": [],
        "notes": [],
    }
    started = time.monotonic()
    deadline = started + timeout
    try:
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=cwd,
            **_popen_kwargs(),
        )
    except FileNotFoundError:
        report["error"] = f"command not found: {argv[0]}"
        report["stderr_excerpt"] = []
        return report
    except OSError as exc:
        report["error"] = _clip(f"spawn failed: {exc}")
        return report

    inbox: queue.Queue = queue.Queue()
    stderr_tail: deque = deque(maxlen=_STDERR_TAIL_LINES)
    threads = [
        threading.Thread(target=_pump_stdout, args=(proc.stdout, inbox), daemon=True),
        threading.Thread(target=_pump_stderr, args=(proc.stderr, stderr_tail), daemon=True),
    ]
    for thread in threads:
        thread.start()

    ids = iter(range(1, 1 << 62))
    fs_refused = False
    tool_calls: dict[str, dict] = {}

    def answer_server_request(message: dict) -> None:
        nonlocal fs_refused
        message_id = message.get("id")
        method = str(message.get("method") or "")
        if method == "session/request_permission":
            report["permission_requests"] += 1
            params = message.get("params") if isinstance(message.get("params"), dict) else {}
            result, chosen = _permission_result(
                params.get("options"), permission_answer)
            report["permission_answer"] = chosen
        else:
            if not fs_refused and method.startswith("fs/"):
                fs_refused = True
                report["notes"].append(f"refused {method} (the probe serves no file requests)")
            result = {"error": {"code": -32601, "message": f"probe does not serve {method}"}}
        if "error" in result:
            _send(proc, {"jsonrpc": "2.0", "id": message_id, "error": result["error"]})
        else:
            _send(proc, {"jsonrpc": "2.0", "id": message_id, "result": result})

    def request(method: str, params: dict, *, on_update=None):
        request_id = next(ids)
        _send(proc, {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        while time.monotonic() < deadline:
            try:
                message = inbox.get(timeout=0.1)
            except queue.Empty:
                if proc.poll() is not None and inbox.empty():
                    raise _ProbeError(
                        f"process exited early (code {proc.returncode}) before answering {method}"
                    ) from None
                continue
            if message is None:
                raise _ProbeError(f"agent closed stdout before answering {method}")
            if "method" in message:
                if "id" in message:
                    answer_server_request(message)
                elif on_update is not None:
                    on_update(message)
                continue
            if message.get("id") != request_id:
                continue
            if "error" in message:
                raise _AcpError(message.get("error") or {})
            return message.get("result")
        raise _Timeout(f"timeout after {timeout:g}s waiting for {method}")

    try:
        t0 = time.monotonic()
        request("initialize", INITIALIZE_PARAMS)
        report["init_ms"] = int((time.monotonic() - t0) * 1000)

        t1 = time.monotonic()
        session = request("session/new", {"cwd": cwd, "mcpServers": []}) or {}
        report["session_ms"] = int((time.monotonic() - t1) * 1000)
        if not isinstance(session, dict):
            raise _ProbeError("session/new returned a non-object result")
        sessions = _model_entries(session)
        for entry in sessions:
            model_id = _entry_id(entry)
            if model_id is None:
                continue
            if _entry_disabled(entry):
                report["models_disabled"] += 1
            else:
                report["models"].append(model_id)
        if not sessions:
            report["notes"].append("session/new carried no model list")
        session_id = str(session.get("sessionId") or "").strip()
        if not session_id:
            raise _ProbeError("session/new returned no sessionId")

        t2 = time.monotonic()
        first_chunk: list[float] = []
        text_parts: list[str] = []

        def on_update(message: dict) -> None:
            params = message.get("params") or {}
            update = params.get("update") if isinstance(params, dict) else None
            if not isinstance(update, dict):
                return
            kind = str(update.get("sessionUpdate") or "").strip() or "unknown"
            report["update_kinds"][kind] = report["update_kinds"].get(kind, 0) + 1
            seen = report["update_keys"].setdefault(kind, [])
            for key in update:
                if isinstance(key, str) and key not in seen and len(seen) < 24:
                    seen.append(key)
            if kind in ("tool_call", "tool_call_update"):
                call = update.get("toolCall") if isinstance(update.get("toolCall"), dict) else {}
                call_id = str(call.get("toolCallId") or update.get("toolCallId") or "").strip()
                key = call_id or f"call-{len(tool_calls) + 1}"
                entry = tool_calls.setdefault(
                    key, {"toolCallId": key, "title": "", "kind": "", "status": ""})
                for field in ("title", "kind", "status"):
                    value = call.get(field) if isinstance(call.get(field), str) else update.get(field)
                    if isinstance(value, str) and value.strip():
                        entry[field] = _clip(value.strip(), 120)
            if kind in ("agent_message_chunk", "agent_thought_chunk") and not first_chunk:
                first_chunk.append((time.monotonic() - t2) * 1000)
            content = update.get("content")
            if isinstance(content, dict) and kind == "agent_message_chunk":
                text = content.get("text")
                if isinstance(text, str):
                    text_parts.append(text)

        result = request(
            "session/prompt",
            {"sessionId": session_id, "prompt": [{"type": "text", "text": prompt_text}]},
            on_update=on_update,
        )
        report["ttft_ms"] = int(first_chunk[0]) if first_chunk else None
        report["turn_s"] = round(time.monotonic() - t2, 3)
        report["reply"] = _clip("".join(text_parts), 500)
        if isinstance(result, dict):
            report["stop_reason"] = result.get("stopReason")
        report["ok"] = True
    except _AcpError as exc:
        report["auth_error_code"] = exc.code if exc.code == -32000 else None
        report["error"] = _clip(f"{type(exc).__name__}: {exc}")
    except _ProbeError as exc:
        report["error"] = _clip(str(exc))
        if isinstance(exc, _Timeout):
            report["notes"].append(f"killed after {timeout:g}s")
    except (OSError, ValueError) as exc:
        report["error"] = _clip(f"{type(exc).__name__}: {exc}")
    finally:
        try:
            _stop_process_tree(proc)
        except (OSError, subprocess.SubprocessError):
            pass
        report["exit_code"] = proc.poll()
        report["tool_calls"] = [tool_calls[key] for key in sorted(tool_calls)]
        report["update_keys"] = {
            key: sorted(value) for key, value in sorted(report["update_keys"].items())
        }
        for thread in threads:
            thread.join(timeout=0.5)
        for line in stderr_tail:
            report["stderr_excerpt"].append(_clip(line))
        report["stderr_excerpt"] = report["stderr_excerpt"][-_STDERR_TAIL_LINES:]
    return report


def build_argv(command: str | None, raw_args: str | None) -> list[str]:
    resolved_command = (command or os.environ.get("ANTIGRAVITY_ACP_COMMAND") or "agy").strip()
    resolved_args = raw_args or os.environ.get("ANTIGRAVITY_ACP_ARGS") or "acp"
    return [resolved_command] + parse_args_list(resolved_args)


def main(cli_args: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--command", default=None, help="CLI binary (default: $ANTIGRAVITY_ACP_COMMAND or agy)")
    ap.add_argument("--args", default=None, help="argv tail as JSON array or shell string (default: acp)")
    ap.add_argument("--timeout", type=float, default=60.0, help="whole-session budget in seconds")
    ap.add_argument("--prompt", default="Reply with exactly: OK", help="text sent as session/prompt")
    ap.add_argument("--cwd", default=None, help="session workspace (default: current directory)")
    ap.add_argument("--permission-answer", choices=("cancelled", "allow"), default="cancelled",
                    help="answer to session/request_permission (default: cancelled, Hermes core's behavior)")
    ap.add_argument("--dry-run", action="store_true", help="print the argv and exit without spawning")
    parsed = ap.parse_args(cli_args)

    argv = build_argv(parsed.command, parsed.args)
    if parsed.dry_run:
        print(json.dumps({"dry_run": True, "argv": [_clip(a, 120) for a in argv]}, indent=2))
        return 0

    report = probe_live(
        argv,
        timeout=parsed.timeout,
        prompt_text=parsed.prompt,
        cwd=parsed.cwd or os.getcwd(),
        permission_answer=parsed.permission_answer,
    )
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
