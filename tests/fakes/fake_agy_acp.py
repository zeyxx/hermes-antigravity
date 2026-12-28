#!/usr/bin/env python3
"""Minimal fake ACP stdio agent for the test suite.

Speaks newline-delimited JSON-RPC: answers ``initialize``, ``session/new``,
``session/prompt`` (and model selection ``session/set_model`` /
``session/set_config_option``) the way an ACP agent does, and nothing else.

Behaviour is driven by environment variables so a test can vary it per run:

``FAKE_AGY_MODE`` (used by the probe tests, default ``normal``)
  normal          advertise two models, one disabled; answer the prompt with "OK"
  permission      send ``session/request_permission`` before answering, then record the
                  outcome the client chose in ``FAKE_AGY_ANSWER``
  hang            never answer ``session/prompt`` (the caller must time out and kill us)
  auth_error      answer ``session/new`` with JSON-RPC error -32000
  stderr_secret   like normal, but write a bearer-shaped secret to stderr first

``FAKE_AGY_SCRIPT`` (used by the ACP-provider tests): JSON list of ops run for
``session/prompt``, in order, instead of the mode default:
  {"op": "permission"}              ask the client; wait for its answer and record it
  {"op": "chunk", "text": "..."}    emit one ``agent_message_chunk``
  {"op": "hang"}                    sleep forever
  {"op": "result", "stopReason": "end_turn"}   answer the prompt and finish

``FAKE_AGY_ADVERTISE``: JSON list of model entries returned by ``session/new``.

``session/new`` also advertises the four measured ACP modes (``default``,
``accept-edits``, ``auto``, ``plan``); ``session/set_mode`` is accepted and
logged like every other received frame.

Introspection (``FAKE_AGY_STATE`` set to a directory):
  env.json                 os.environ snapshot of the child
  frames.jsonl             every line the agent received
  permission_answer.txt    outcome of the last permission answer received
  pids/<pid>               live child markers (removed at exit)
"""
from __future__ import annotations

import atexit
import json
import os
import sys
import time
from pathlib import Path

_LINES = iter(sys.stdin)
_STATE = Path(os.environ["FAKE_AGY_STATE"]) if os.environ.get("FAKE_AGY_STATE") else None


def _state_write(name: str, text: str, *, append: bool = False) -> None:
    if _STATE is None:
        return
    _STATE.mkdir(parents=True, exist_ok=True)
    mode = "a" if append else "w"
    with open(_STATE / name, mode, encoding="utf-8") as handle:
        handle.write(text)


def _log(raw: str) -> None:
    path = os.environ.get("FAKE_AGY_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(raw + "\n")
    _state_write("frames.jsonl", raw + "\n", append=True)


def _read() -> dict | None:
    while True:
        raw = next(_LINES, None)
        if raw is None:
            return None
        raw = raw.strip()
        if not raw:
            continue
        _log(raw)
        try:
            return json.loads(raw)
        except Exception:
            return {"raw": raw}


def _send(message: dict) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def _record_permission(answer: object) -> None:
    text = str(answer)
    _state_write("permission_answer.txt", text)
    answer_path = os.environ.get("FAKE_AGY_ANSWER", "")
    if answer_path:
        with open(answer_path, "w", encoding="utf-8") as handle:
            handle.write(text)


def _ask_permission(next_id: int) -> None:
    _send({
        "jsonrpc": "2.0", "id": next_id, "method": "session/request_permission",
        "params": {
            "sessionId": "fake-session-1",
            "toolCall": {"toolCallId": "t1", "title": "run a command"},
            "options": [
                {"optionId": "allow", "name": "Allow", "kind": "allow_once"},
                {"optionId": "deny", "name": "Deny", "kind": "reject_once"},
            ],
        },
    })
    outcome = "no-answer"
    while True:
        reply = _read()
        if reply is None:
            break
        if reply.get("id") == next_id:
            result = reply.get("result") or {}
            choice = result.get("outcome") if isinstance(result, dict) else None
            outcome = str(choice.get("outcome") if isinstance(choice, dict) else choice)
            break
    _record_permission(outcome)


def _advertised_models() -> list:
    raw = os.environ.get("FAKE_AGY_ADVERTISE", "").strip()
    if raw:
        try:
            loaded = json.loads(raw)
        except Exception:
            loaded = []
        if isinstance(loaded, list):
            return loaded
    return [
        {"modelId": "fake-model-a"},
        {"modelId": "fake-model-b", "_meta": {"disabled": True}},
    ]


def _chunk(text: str) -> None:
    _send({
        "jsonrpc": "2.0", "method": "session/update",
        "params": {
            "sessionId": "fake-session-1",
            "update": {
                "sessionUpdate": "agent_message_chunk",
                "content": {"type": "text", "text": text},
            },
        },
    })


def _record_child() -> None:
    state = _STATE
    if state is None:
        return
    pid_file = state / "pids" / str(os.getpid())

    def _remove() -> None:
        try:
            pid_file.unlink()
        except OSError:
            pass

    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text("", encoding="utf-8")
    atexit.register(_remove)
    (state / "env.json").write_text(json.dumps(dict(os.environ)), encoding="utf-8")


def _answer_prompt(message_id: object, mode: str) -> None:
    script_raw = os.environ.get("FAKE_AGY_SCRIPT", "").strip()
    if script_raw:
        for step in json.loads(script_raw):
            op = step.get("op")
            if op == "permission":
                _ask_permission(9001)
            elif op == "chunk":
                _chunk(str(step.get("text") or ""))
            elif op == "hang":
                time.sleep(3600)
            elif op == "result":
                result: dict = {"stopReason": step.get("stopReason") or "end_turn"}
                if isinstance(step.get("usage"), dict):
                    result["usage"] = step["usage"]
                _send({"jsonrpc": "2.0", "id": message_id, "result": result})
                return
        _send({"jsonrpc": "2.0", "id": message_id, "result": {"stopReason": "end_turn"}})
        return
    if mode == "hang":
        time.sleep(3600)
    if mode == "permission":
        _ask_permission(9001)
    # Legacy mode payload, also what the probe tests assert against.
    _send({
        "jsonrpc": "2.0", "method": "session/update",
        "params": {
            "sessionId": "fake-session-1",
            "update": {
                "sessionUpdate": "tool_call",
                "toolCallId": "call-1",
                "title": "list files",
                "kind": "read",
                "status": "pending",
            },
        },
    })
    _send({
        "jsonrpc": "2.0", "method": "session/update",
        "params": {
            "sessionId": "fake-session-1",
            "update": {
                "sessionUpdate": "tool_call_update",
                "toolCallId": "call-1",
                "status": "completed",
            },
        },
    })
    _chunk("OK")
    _send({"jsonrpc": "2.0", "id": message_id, "result": {"stopReason": "end_turn"}})


def main() -> int:
    mode = os.environ.get("FAKE_AGY_MODE", "normal").strip() or "normal"
    _record_child()
    if mode == "stderr_secret":
        sys.stderr.write("Authorization: Bearer FAKE-SECRET-TOKEN-123456\n")
        sys.stderr.flush()

    while True:
        message = _read()
        if message is None:
            return 0
        if "method" not in message:
            continue  # a response to one of our requests; read in the permission branch
        method = message.get("method")
        message_id = message.get("id")
        if message_id is None:
            continue  # notification; ignore

        if method == "initialize":
            caps_raw = os.environ.get("FAKE_AGY_AGENT_CAPABILITIES", "").strip()
            agent_caps = {}
            if caps_raw:
                try:
                    loaded_caps = json.loads(caps_raw)
                except Exception:
                    loaded_caps = {}
                if isinstance(loaded_caps, dict):
                    agent_caps = loaded_caps
            _send({
                "jsonrpc": "2.0", "id": message_id,
                "result": {"protocolVersion": 1, "agentCapabilities": agent_caps, "authMethods": []},
            })
        elif method == "session/new":
            if mode == "auth_error":
                _send({
                    "jsonrpc": "2.0", "id": message_id,
                    "error": {"code": -32000, "message": "Authentication required"},
                })
            else:
                entries = _advertised_models()
                current = ""
                for entry in entries:
                    if not isinstance(entry, dict) or not entry.get("modelId"):
                        continue
                    meta = entry.get("_meta")
                    if isinstance(meta, dict) and meta.get("disabled"):
                        continue
                    current = str(entry["modelId"])
                    break
                model_options = []
                for entry in entries:
                    if not isinstance(entry, dict) or not entry.get("modelId"):
                        continue
                    option: dict = {"value": str(entry["modelId"])}
                    if isinstance(entry.get("_meta"), dict):
                        option["_meta"] = entry["_meta"]
                    model_options.append(option)
                _send({
                    "jsonrpc": "2.0", "id": message_id,
                    "result": {
                        "sessionId": "fake-session-1",
                        "models": {"currentModelId": current, "availableModels": entries},
                        "configOptions": [
                            {"id": "model", "name": "Model", "category": "model", "type": "select",
                             "currentValue": current, "options": model_options},
                            {"id": "thought_level", "name": "Thinking Level", "category": "thought_level",
                             "type": "select", "currentValue": "high",
                             "options": [{"value": "low"}, {"value": "medium"},
                                         {"value": "high"}, {"value": "xhigh"}]},
                        ],
                        "modes": {
                            "currentModeId": "default",
                            "availableModes": [
                                {"id": "default", "name": "Default"},
                                {"id": "accept-edits", "name": "Accept edits"},
                                {"id": "auto", "name": "Auto"},
                                {"id": "plan", "name": "Plan"},
                            ],
                        },
                    },
                })
        elif method == "session/set_config_option":
            params = message.get("params") if isinstance(message.get("params"), dict) else {}
            if params.get("configId") == "thought_level" and params.get("value") not in ("low", "medium", "high", "xhigh"):
                _send({
                    "jsonrpc": "2.0", "id": message_id,
                    "error": {"code": -32602, "message": "invalid thought_level value"},
                })
            else:
                _send({"jsonrpc": "2.0", "id": message_id, "result": {}})
        elif method in ("session/set_model", "session/set_mode"):
            _send({"jsonrpc": "2.0", "id": message_id, "result": {}})
        elif method == "session/prompt":
            _answer_prompt(message_id, mode)
        else:
            _send({
                "jsonrpc": "2.0", "id": message_id,
                "error": {"code": -32601, "message": f"unknown method {method}"},
            })


if __name__ == "__main__":
    raise SystemExit(main())
