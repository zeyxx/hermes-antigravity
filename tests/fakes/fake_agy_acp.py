#!/usr/bin/env python3
"""Minimal fake ACP stdio agent for the probe tests.

Speaks newline-delimited JSON-RPC: answers ``initialize``, ``session/new`` and
``session/prompt`` the way an ACP agent does, and nothing else.

Modes, selected by ``FAKE_AGY_MODE`` (default ``normal``):
  normal          advertise two models, one disabled; answer the prompt with "OK"
  permission      send ``session/request_permission`` before answering, then record the
                  outcome the client chose in ``FAKE_AGY_ANSWER``
  hang            never answer ``session/prompt`` (the probe must time out and kill us)
  auth_error      answer ``session/new`` with JSON-RPC error -32000
  stderr_secret   like normal, but write a bearer-shaped secret to stderr first

``FAKE_AGY_LOG`` (optional) receives every line the agent reads, so a test can assert
what the probe actually sent.
"""
from __future__ import annotations

import json
import os
import sys
import time

_LINES = iter(sys.stdin)


def _log(raw: str) -> None:
    path = os.environ.get("FAKE_AGY_LOG")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(raw + "\n")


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


def main() -> int:
    mode = os.environ.get("FAKE_AGY_MODE", "normal").strip() or "normal"
    answer_path = os.environ.get("FAKE_AGY_ANSWER", "")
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
            _send({
                "jsonrpc": "2.0", "id": message_id,
                "result": {"protocolVersion": 1, "agentCapabilities": {}, "authMethods": []},
            })
        elif method == "session/new":
            if mode == "auth_error":
                _send({
                    "jsonrpc": "2.0", "id": message_id,
                    "error": {"code": -32000, "message": "Authentication required"},
                })
            else:
                _send({
                    "jsonrpc": "2.0", "id": message_id,
                    "result": {
                        "sessionId": "fake-session-1",
                        "models": {
                            "currentModelId": "fake-model-a",
                            "availableModels": [
                                {"modelId": "fake-model-a"},
                                {"modelId": "fake-model-b", "_meta": {"disabled": True}},
                            ],
                        },
                    },
                })
        elif method == "session/prompt":
            if mode == "hang":
                time.sleep(3600)
            if mode == "permission":
                _send({
                    "jsonrpc": "2.0", "id": 9001, "method": "session/request_permission",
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
                    if reply.get("id") == 9001:
                        result = reply.get("result") or {}
                        choice = result.get("outcome") if isinstance(result, dict) else None
                        outcome = str(choice.get("outcome") if isinstance(choice, dict) else choice)
                        break
                if answer_path:
                    with open(answer_path, "w", encoding="utf-8") as handle:
                        handle.write(outcome)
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
            _send({
                "jsonrpc": "2.0", "method": "session/update",
                "params": {
                    "sessionId": "fake-session-1",
                    "update": {
                        "sessionUpdate": "agent_message_chunk",
                        "content": {"type": "text", "text": "OK"},
                    },
                },
            })
            _send({"jsonrpc": "2.0", "id": message_id, "result": {"stopReason": "end_turn"}})
        else:
            _send({
                "jsonrpc": "2.0", "id": message_id,
                "error": {"code": -32601, "message": f"unknown method {method}"},
            })


if __name__ == "__main__":
    raise SystemExit(main())
