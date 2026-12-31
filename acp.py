"""ACP provider — the official Antigravity CLI (``agy acp``) for Hermes Agent.

This is the plugin's only provider, ``antigravity-acp`` (alias ``agy-acp``). It
drives the official Antigravity CLI over the Agent Client Protocol through the
public Hermes Python SDK's built-in ACP client. The fork line pairs with the
fork core ``talaria/dev`` and keeps its fork hooks: session mode, thought level,
opt-in native permissions, and event-aware prompt rendering. The direct-OAuth
transport was removed in v3.0.0 because it impersonated Google's official
client and led to account bans.

Measured behaviour (issue #61, ``agy`` 1.5.30 → 1.5.32) is recorded in
``docs/measurements/2026-12-16-agy-acp.md``; end-to-end Hermes relay runs are
in ``docs/measurements/2026-12-17-hermes-acp-relay.md``. Under ACP the CLI
owns the agent loop. With a core that exposes ``AcpOptions.mcp_bridge`` this
profile routes Hermes tools through the core's loopback MCP bridge and asks
Antigravity to disable its native tools. On current CLIs, which ignore the
``disabledTools`` metadata, the core also writes a locked custom agent profile
into the workspace and the CLI selects it with ``--agent``. Older cores fall
back to prompt-text tool declarations and ``<tool_call>`` parsing, where a
native gated tool is answered with ``cancelled``. Each turn spawns a process.
"""
from __future__ import annotations

import json
import logging
import math
import re
import shlex
import shutil
import subprocess
import time
from dataclasses import fields as _dataclass_fields
from datetime import datetime, timezone
from types import MethodType, SimpleNamespace
from typing import Any

from hermes_sdk.models import AccountUsage, AcpOptions, UnscopedSecretError, UsageWindow
from hermes_sdk.providers import ProviderProfile

logger = logging.getLogger(__name__)

ACP_SIGNIN_HINT = (
    "antigravity-acp has no Hermes-side sign-in: the official Antigravity CLI owns it. "
    "Run `agy login` in a terminal to sign in, then use the provider."
)
_ACP_UNSIGNED_MARKERS = (
    "not logged in", "not signed in", "sign in required", "sign-in required", "login required",
    "unauthenticated", "authentication required", "please sign in", "sign in to continue", "login expired",
)

# Antigravity native tools disabled in legacy bridge mode so execution stays in Hermes. The
# list is the measured agy 1.5.2 / 1.5.15 matrix also carried by rhgo1749/hermes-antigravity-acp
# (MIT); current CLIs ignore this metadata, so bridge_workspace_files adds a locked custom agent,
# while this list stays for older runtimes. Keep it in sync when a new CLI names a native tool.
_ANTIGRAVITY_NATIVE_TOOLS = (
    "view_file", "view_file_outline", "view_code_item", "multimodal_view_file", "list_dir", "list_directory",
    "find_by_name", "grep_search", "code_search", "codebase_search", "write_to_file", "write_file",
    "edit_file", "replace_file_content", "multi_edit", "delete_directory", "run_command", "read_terminal",
    "read_url_content", "read_url", "search_web", "read_browser_page", "fetch_media", "generate_image",
    "execute_notebook", "invoke_subagent", "manage_subagents", "manage_task", "run_workflow", "skill_search",
    "trajectory_search", "list_resources", "read_resource", "read_file", "send_message", "schedule",
    "define_subagent", "swarm", "ask_question", "browser_get_dom", "browser_get_network_request",
    "browser_list_network_requests", "capture_browser_console_logs", "capture_browser_screenshot",
    "list_browser_pages", "command_status", "search_in_file", "view_content_chunk", "read_board",
    "manage_inbox", "notify_user", "list_permissions", "list_plugin_accounts", "search_marketplace",
    "swarm_wait",
)
_MCP_MAX_OUTPUT_BYTES = 256 * 1024
# Measured agy 1.6.7 silent tail-truncation cutoff: 191,585 UTF-8 bytes kept
# in both 200,000-byte and 400,000-byte synthetic session/prompt probes (2026-12-31).
# Cap at 150,000 bytes (~21.7% headroom) so Hermes triggers byte-scored compaction
# before agy silently drops the tail of the flattened transcript.
_MAX_PROMPT_BYTES = 150_000
_BRIDGE_AGENT_NAME = "hermes-bridge"
_BRIDGE_AGENT_FILE = f".agents/agents/{_BRIDGE_AGENT_NAME}/agent.md"
_BRIDGE_AGENT_DOC = """---
name: hermes-bridge
description: Hermes bridge agent with native tools disabled
mainAgent: true
subagent: false
inheritMcp: false
tools: []
---

Use only the MCP bridge tools exposed for this Hermes session. Native CLI tools are unavailable.
"""


def _acp_field_names() -> set[str]:
    try:
        return {field.name for field in _dataclass_fields(AcpOptions)}
    except TypeError:
        return set()


def _profile_field_names() -> set[str]:
    try:
        return {field.name for field in _dataclass_fields(ProviderProfile)}
    except TypeError:
        return set()


def _bridge_agent_supported() -> bool:
    """True when the core can create and declare the locked custom agent workspace file."""
    return {"mcp_bridge", "session_meta", "bridge_workspace_files"} <= _acp_field_names()


def _acp_options() -> AcpOptions:
    """Enable the core Parked-MCP bridge when this Hermes core exposes it.

    Plugin code must still load on Hermes 1.1.0 where ``AcpOptions`` only has
    ``env``/``select_model``/``timeout``; feature-detect the dataclass fields
    instead of pinning a newer core.
    """
    available = _acp_field_names()
    if "mcp_bridge" not in available or "session_meta" not in available:
        return AcpOptions()
    kwargs: dict[str, Any] = {
        "mcp_bridge": True,
        "session_meta": {
            "antigravity": {
                "disabledTools": list(_ANTIGRAVITY_NATIVE_TOOLS),
                "eagerMcpServers": ["$mcp_server"],
                "mcpMaxOutputBytes": _MCP_MAX_OUTPUT_BYTES,
            },
        },
    }
    if "bridge_tool_timeout" in available:
        kwargs["bridge_tool_timeout"] = 170.0
    if "bridge_workspace_files" in available:
        kwargs["bridge_workspace_files"] = {_BRIDGE_AGENT_FILE: _BRIDGE_AGENT_DOC}
    if "max_prompt_bytes" in available:
        kwargs["max_prompt_bytes"] = _MAX_PROMPT_BYTES
    if "bridge_image_encoding" in available:
        # agy 1.6.7 drops bare MCP tools/call image blocks (#112) but inlines
        # MCP EmbeddedResource blocks cleanly (EXACT_MATCH=true, 0 list_resources).
        kwargs["bridge_image_encoding"] = "embedded_resource"
    return AcpOptions(**kwargs)


def antigravity_acp_auth_handler(action: str, args: Any) -> bool:
    """``hermes auth <action> antigravity-acp``: point at the CLI's own sign-in.

    No Hermes credential is involved, so no credential-pool row is created. ``refresh`` is
    left to the core (there is nothing to rotate).
    """
    if action not in ("add", "status", "logout"):
        return False
    print(ACP_SIGNIN_HINT)
    if action == "logout":
        print("Nothing to sign out of on the Hermes side: run `agy` to manage its own session.")
    return True


# ── Fork-only prompt rendering + text bridge helpers ────────────────────────
# The fork line keeps the event-aware prompt renderer and the prompt-text tool
# bridge available through the public SDK without importing Hermes core modules.
# The bridge helpers are adapted from Hermes core agent/acp_openai_bridge.py
# (MIT, same project) so the plugin stays within the SDK-only import boundary.
_TOOL_CALL_BLOCK_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.DOTALL)
_TOOL_CALL_JSON_RE = re.compile(
    r'\{\s*"id"\s*:\s*"[^"]+"\s*,\s*"type"\s*:\s*"function"\s*,\s*"function"\s*:\s*\{.*?\}\s*\}',
    re.DOTALL,
)
_TOOL_CALL_CONTRACT = (
    "Available tools (OpenAI function schema). "
    "When using a tool, emit ONLY <tool_call>{...}</tool_call> with one JSON object "
    "containing id/type/function{name,arguments}. arguments must be a JSON string."
)
_PROMPT_PREAMBLE = (
    "You are being used as the active ACP agent backend for Hermes.",
    "Use ACP capabilities to complete tasks.",
    "IMPORTANT: If you take an action with a tool, you MUST output tool calls using <tool_call>{...}</tool_call> blocks with JSON exactly in OpenAI function-call shape.",
    "If no tool is needed, answer normally.",
)
_ROLE_LABELS = {"system": "System", "user": "User", "assistant": "Assistant", "tool": "Tool", "context": "Context"}
_INTERNAL_NOTICE_PREFIXES = (
    "[ASYNC DELEGATION", "[CONTEXT COMPACTION", "[OUT-OF-BAND",
    "[INTERNAL NOTIFICATION", "[CRONJOB", "[BACKGROUND",
)
_DELIVERY_DONE_RE = re.compile(r"^\[ASYNC DELEGATION (?:BATCH )?COMPLETE — ([A-Za-z0-9_.:-]+)\]", re.MULTILINE)
_DELIVERY_FAILED_RE = re.compile(r"^\[ASYNC DELEGATION TASK FAILED — ([A-Za-z0-9_.:-]+)", re.MULTILINE)
_DISPATCH_WAIT_NOTE = (
    "Results are delivered only after you END YOUR TURN: do anything that does not "
    "depend on them, then stop with a one-line status."
)
_DISPATCH_WAIT_NOTE_REPLACEMENT = (
    "Their results arrive later as a separate Hermes internal event named [ASYNC DELEGATION ...]; "
    "when that event is present in this transcript, act on the delivered results immediately "
    "instead of reporting that agents are still running."
)
_MAX_TOOL_ARGS_CHARS = 4000


class _StreamChunks(list):
    """Chunk list carrying response-level attributes across the stream path."""


def _build_openai_tool_call(*, call_id: str, name: str, arguments: str) -> Any:
    try:
        from openai.types.chat.chat_completion_message_tool_call import ChatCompletionMessageToolCall, Function
    except Exception:  # pragma: no cover - OpenAI types are present with Hermes core
        return SimpleNamespace(
            id=call_id, call_id=call_id, type="function",
            function=SimpleNamespace(name=name, arguments=arguments),
        )
    return ChatCompletionMessageToolCall(
        id=call_id, call_id=call_id, response_item_id=None, type="function",
        function=Function(name=name, arguments=arguments),
    )


def _completion_to_stream_chunks(completion: Any) -> _StreamChunks:
    choice = completion.choices[0]
    message = choice.message
    tool_call_deltas = None
    if message.tool_calls:
        tool_call_deltas = [
            SimpleNamespace(
                index=index, id=getattr(tool_call, "id", None), type=getattr(tool_call, "type", "function"),
                function=SimpleNamespace(
                    name=getattr(tool_call.function, "name", None),
                    arguments=getattr(tool_call.function, "arguments", None)),
            )
            for index, tool_call in enumerate(message.tool_calls)
        ]
    delta = SimpleNamespace(
        role="assistant", content=message.content or None, tool_calls=tool_call_deltas,
        reasoning_content=getattr(message, "reasoning_content", None),
        reasoning=getattr(message, "reasoning", None),
    )
    data_chunk = SimpleNamespace(
        choices=[SimpleNamespace(index=0, delta=delta, finish_reason=choice.finish_reason)],
        model=completion.model, usage=None,
    )
    usage_chunk = SimpleNamespace(choices=[], model=completion.model, usage=completion.usage)
    chunks = _StreamChunks([data_chunk, usage_chunk])
    for key, value in vars(completion).items():
        if key not in ("choices", "usage", "model"):
            setattr(chunks, key, value)
    return chunks


def _tool_specs_from_openai_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    for tool in tools or []:
        function = tool.get("function") if isinstance(tool, dict) else None
        name = function.get("name") if isinstance(function, dict) else None
        if not isinstance(name, str) or not name.strip():
            continue
        specs.append({
            "name": name.strip(),
            "description": function.get("description", ""),
            "parameters": function.get("parameters", {}),
        })
    return specs


def _render_tool_bridge_sections(tools: list[dict[str, Any]] | None, tool_choice: Any = None) -> list[str]:
    specs = _tool_specs_from_openai_tools(tools)
    sections: list[str] = []
    if specs:
        sections.append(_TOOL_CALL_CONTRACT + "\n" + json.dumps(specs, ensure_ascii=False))
    if tool_choice is not None:
        sections.append(f"Tool choice hint: {json.dumps(tool_choice, ensure_ascii=False)}")
    return sections


def _parse_tool_call(raw_json: str, ordinal: int) -> Any | None:
    try:
        obj = json.loads(raw_json)
    except Exception:
        return None
    function = obj.get("function") if isinstance(obj, dict) else None
    name = function.get("name") if isinstance(function, dict) else None
    if not isinstance(name, str) or not name.strip():
        return None
    fn_args = function.get("arguments", "{}")
    if not isinstance(fn_args, str):
        fn_args = json.dumps(fn_args, ensure_ascii=False)
    call_id = obj.get("id")
    if not isinstance(call_id, str) or not call_id.strip():
        call_id = f"acp_call_{ordinal}"
    return _build_openai_tool_call(call_id=call_id, name=name.strip(), arguments=fn_args)


def _extract_tool_calls_from_text(text: str) -> tuple[list[Any], str]:
    if not isinstance(text, str) or not text.strip():
        return [], ""
    extracted: list[Any] = []
    consumed_spans: list[tuple[int, int]] = []
    for pattern, group in ((_TOOL_CALL_BLOCK_RE, 1), (_TOOL_CALL_JSON_RE, 0)):
        for match in pattern.finditer(text):
            call = _parse_tool_call(match.group(group), len(extracted) + 1)
            if call is not None:
                extracted.append(call)
            consumed_spans.append((match.start(), match.end()))
        if extracted:
            break
    if not consumed_spans:
        return extracted, text.strip()
    consumed_spans.sort()
    merged: list[tuple[int, int]] = []
    for start, end in consumed_spans:
        if not merged or start > merged[-1][1]:
            merged.append((start, end))
        else:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
    parts: list[str] = []
    cursor = 0
    for start, end in merged:
        if cursor < start:
            parts.append(text[cursor:start])
        cursor = max(cursor, end)
    if cursor < len(text):
        parts.append(text[cursor:])
    return extracted, "\n".join(part.strip() for part in parts if part and part.strip()).strip()


def _render_content(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, dict):
        if "text" in content:
            return str(content.get("text") or "").strip()
        return content["content"].strip() if isinstance(content.get("content"), str) else json.dumps(content, ensure_ascii=True)
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                if item.strip():
                    parts.append(item.strip())
            elif isinstance(item, dict) and isinstance(item.get("text"), str) and item["text"].strip():
                parts.append(item["text"].strip())
        return "\n".join(parts).strip()
    return str(content).strip()


def _render_tool_calls(tool_calls: Any) -> str:
    if not isinstance(tool_calls, list):
        return ""
    lines = []
    for call in tool_calls:
        if not isinstance(call, dict):
            continue
        function = call.get("function") if isinstance(call.get("function"), dict) else {}
        name = str(function.get("name") or call.get("name") or "unknown")
        arguments = function.get("arguments")
        if arguments is None:
            arguments = call.get("arguments")
        if isinstance(arguments, (dict, list)):
            arguments = json.dumps(arguments, ensure_ascii=False)
        arguments = str(arguments or "")
        if len(arguments) > _MAX_TOOL_ARGS_CHARS:
            arguments = f"{arguments[:_MAX_TOOL_ARGS_CHARS]}…[+{len(arguments) - _MAX_TOOL_ARGS_CHARS} chars]"
        lines.append(f"[assistant tool_call] {name}({arguments})")
    return "\n".join(lines)


def _is_internal_event(role: str, body: str) -> bool:
    return role != "assistant" and body.lstrip().startswith(_INTERNAL_NOTICE_PREFIXES)


def _runtime_state_section(messages: list[Any]) -> str:
    done: list[str] = []
    failed: list[str] = []
    for message in (m for m in messages if isinstance(m, dict)):
        role = str(message.get("role") or "unknown").strip().lower()
        if role == "assistant":
            continue
        text = _render_content(message.get("content"))
        for ident in _DELIVERY_DONE_RE.findall(text):
            if ident not in done:
                done.append(ident)
        for ident in _DELIVERY_FAILED_RE.findall(text):
            if ident not in failed:
                failed.append(ident)
    if not done and not failed:
        return ""
    lines = ["Hermes runtime state (authoritative, newer than any assistant line that says work is still running):"]
    for ident in done:
        lines.append(f"- Background delegation {ident}: FINISHED. Its consolidated results are delivered below as a Hermes internal event.")
    for ident in failed:
        lines.append(f"- Background delegation {ident}: a task FAILED as reported in the transcript below.")
    lines.append("- Act on the delivered results now. Do not answer that subagents are still running or that you are waiting for them; those earlier assistant lines are stale.")
    return "\n".join(lines)


def render_prompt(messages: list[Any], *, model: str | None = None, tools: Any = None, tool_choice: Any = None) -> str:
    """Build the ACP prompt text with Hermes event semantics preserved."""
    sections: list[str] = [*_PROMPT_PREAMBLE]
    sections.extend(_render_tool_bridge_sections(tools, tool_choice))
    state = _runtime_state_section(messages)
    if state:
        sections.append(state)
    transcript: list[str] = []
    for message in (m for m in messages if isinstance(m, dict)):
        role = str(message.get("role") or "unknown").strip().lower()
        body = _render_content(message.get("content"))
        if role == "assistant":
            calls = _render_tool_calls(message.get("tool_calls"))
            body = "\n\n".join(part for part in (body, calls) if part)
        if not body:
            continue
        body = body.replace(_DISPATCH_WAIT_NOTE, _DISPATCH_WAIT_NOTE_REPLACEMENT)
        if _is_internal_event(role, body):
            transcript.append(f"Hermes internal event (not user input):\n{body}")
        else:
            transcript.append(f"{_ROLE_LABELS.get(role, 'Context')}:\n{body}")
    if transcript:
        sections.append("Conversation transcript:\n\n" + "\n\n".join(transcript))
    last = messages[-1] if messages else None
    last_role = str(last.get("role") or "").strip().lower() if isinstance(last, dict) else ""
    last_body = _render_content(last.get("content")) if isinstance(last, dict) else ""
    if _is_internal_event(last_role, last_body):
        sections.append(
            "The latest transcript entry is a Hermes internal event, not a human message. "
            "Produce the answer from the delivered results now."
        )
    else:
        sections.append("Continue the conversation from the latest user request.")
    return "\n\n".join(section.strip() for section in sections if section and section.strip())


def _acp_timeout(timeout: Any) -> float:
    if isinstance(timeout, (int, float)):
        return float(timeout)
    candidates = [getattr(timeout, attr, None) for attr in ("read", "write", "connect", "pool", "timeout")]
    return max((float(value) for value in candidates if isinstance(value, (int, float))), default=900.0)


def _antigravity_create_chat_completion(
    self: Any, *, model: str | None = None, messages: list[dict[str, Any]] | None = None,
    timeout: Any = None, tools: list[dict[str, Any]] | None = None,
    tool_choice: Any = None, stream: bool = False, **kwargs: Any,
) -> Any:
    """Fork prompt path on top of the SDK-built ACP client.

    Bridge turns keep the core Parked-MCP implementation; prompt turns use the
    plugin's event-aware renderer and text tool bridge, preserving live
    streaming and prompt-result usage from the core client.
    """
    core_create = getattr(self, "_antigravity_core_create", None)
    if getattr(self, "_mcp_bridge", False):
        return core_create(
            model=model, messages=messages, timeout=timeout, tools=tools,
            tool_choice=tool_choice, stream=stream, **kwargs)
    if not callable(getattr(self, "_run_prompt", None)):
        return core_create(
            model=model, messages=messages, timeout=timeout, tools=tools,
            tool_choice=tool_choice, stream=stream, **kwargs)
    prompt_text = render_prompt(messages or [], model=model, tools=tools, tool_choice=tool_choice)
    timeout_seconds = _acp_timeout(timeout)
    cap = getattr(self, "_timeout_cap", None)
    if cap is not None:
        timeout_seconds = min(timeout_seconds, cap)
    can_stream = getattr(self, "_can_stream_prompt", None)
    streamer = getattr(self, "_stream_chat_completion", None)
    if stream and callable(can_stream) and can_stream() and callable(streamer):
        return streamer(prompt_text=prompt_text, model=model, timeout_seconds=timeout_seconds)
    turn_usage = getattr(self, "_turn_usage", None)
    if turn_usage is not None:
        turn_usage.value = None
    response_text, reasoning = self._run_prompt(prompt_text, timeout_seconds=timeout_seconds, model=model)
    tool_calls, cleaned_text = _extract_tool_calls_from_text(response_text)
    if "<tool_call" in response_text and not tool_calls:
        logger.warning("%s: response contained <tool_call but no block parsed; kept as plain text.", self.label)
    message = SimpleNamespace(
        content=cleaned_text, tool_calls=tool_calls, reasoning=reasoning or None,
        reasoning_content=reasoning or None, reasoning_details=None,
    )
    usage = getattr(turn_usage, "value", None) if turn_usage is not None else None
    if usage is None:
        usage = SimpleNamespace(
            prompt_tokens=0, completion_tokens=0, total_tokens=0,
            prompt_tokens_details=SimpleNamespace(cached_tokens=0))
    completion = SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason="tool_calls" if tool_calls else "stop")],
        usage=usage,
        model=model or self.placeholder_model,
    )
    return _completion_to_stream_chunks(completion) if stream else completion


class AntigravityACPProfile(ProviderProfile):
    """Primary profile: the official Antigravity CLI over ACP (``agy acp``).

    The transport is the SDK's built-in ACP client (``use_builtin_acp=True``) so
    the plugin imports no Hermes core modules. The profile keeps the CLI's
    vendor-specific error hints and ``_meta.disabled`` filter by decorating the
    client returned by the public provider base.
    """

    # Set by the SDK package factory; ``None`` keeps a directly built profile usable.
    services: Any = None

    def _launch_overrides(self) -> tuple[str | None, list[str] | None]:
        """Resolve the profile's declared command/args env overrides through the SDK.

        The host resolves these at chat launch and passes them in ``create_client`` kwargs.
        Profile-owned discovery/setup calls have no caller-supplied launch, so they read the
        declared values from the SDK's profile-scoped secret reader instead of the process
        environment directly.
        """
        if self.services is None:
            return None, None
        command = (self.services.secrets.get("ANTIGRAVITY_ACP_COMMAND") or "").strip() or None
        raw_args = (self.services.secrets.get("ANTIGRAVITY_ACP_ARGS") or "").strip()
        args = shlex.split(raw_args) if raw_args else None
        return command, args

    def _model_entry_disabled(self, entry: dict[str, Any]) -> bool:
        """``_meta.disabled`` entries are unavailable to this account."""
        meta = entry.get("_meta")
        return bool(entry.get("disabled") or (isinstance(meta, dict) and meta.get("disabled")))

    def _early_exit_error(self, stderr_text: str) -> str | None:
        """Name the sign-in fix when the CLI exits before answering, signed out."""
        lines = (stderr_text or "").lower().splitlines()
        for line in lines:
            # Authentication failures from these components are not evidence of an agy sign-out.
            if any(component in line for component in ("dbus", "d-bus", "keyring", "polkit", "proxy")):
                continue
            if any(marker in line for marker in _ACP_UNSIGNED_MARKERS):
                return f"Antigravity ACP: {ACP_SIGNIN_HINT}"
        return None

    def create_client(self, **client_kwargs: Any) -> Any:
        """Return the SDK's built-in ACP client with the Antigravity CLI hints."""
        if not client_kwargs.get("base_url"):
            client_kwargs["base_url"] = "acp://antigravity-acp"
        if self.services is not None and (
            not (client_kwargs.get("command") or client_kwargs.get("acp_command"))
            or (client_kwargs.get("args") is None and client_kwargs.get("acp_args") is None)
        ):
            command, args = self._launch_overrides()
            if command and not (client_kwargs.get("command") or client_kwargs.get("acp_command")):
                client_kwargs["command"] = command
            if args is not None and client_kwargs.get("args") is None and client_kwargs.get("acp_args") is None:
                client_kwargs["args"] = args
        client = super().create_client(**client_kwargs)
        if client is None:
            return None
        client.label = "Antigravity ACP"
        client.missing_command_hint = (
            "Install the official Antigravity CLI (agy) or set ANTIGRAVITY_ACP_COMMAND."
        )
        client.auth_required_hint = ACP_SIGNIN_HINT
        client.unsupported_transport_hint = (
            "Point this provider at an `agy` build whose `agy acp` subcommand exists."
        )
        client.model_entry_disabled = self._model_entry_disabled
        client.early_exit_error = self._early_exit_error
        # Fork hooks read by the paired core ACPClient (mode, thought level, native permissions).
        client.mode_env_var = "ANTIGRAVITY_ACP_MODE"
        client.thought_level_env_var = "ANTIGRAVITY_ACP_THOUGHT_LEVEL"
        client.permission_env_var = "ANTIGRAVITY_ACP_PERMISSION"
        # Feature-detected fork hook: let /acp runtime overrides win over the env vars above.
        enable_runtime_overrides = getattr(client, "enable_runtime_overrides", None)
        if callable(enable_runtime_overrides):
            enable_runtime_overrides()
        # Fork event-aware prompt renderer, layered over the SDK-built ACP client.
        client._antigravity_core_create = client.chat.completions.create
        override = MethodType(_antigravity_create_chat_completion, client)
        client._create_chat_completion = override
        client.chat.completions.create = override
        client._antigravity_prompt_override = True
        return client

    def discover_models(self, **_: Any) -> list[dict[str, Any]]:
        """Live models advertised by ``session/new``.

        ``[]`` (not ``None``) on failure: ``static_models`` and ``fallback_models`` are
        deliberately empty, so a broken CLI never resurrects curated ids.
        """
        try:
            models = self.create_client().list_models()
        except UnscopedSecretError:
            raise
        except Exception as exc:
            # Exception messages may contain runtime environment data.
            logger.warning("Antigravity ACP model discovery failed (%s)", type(exc).__name__)
            return []
        return [{"id": model_id, "label": model_id} for model_id in models]

    def fetch_models(self, **_: Any) -> list[str] | None:
        """Live catalog for Hermes' picker (``/model`` and Desktop), via ``session/new``."""
        try:
            rows = self.discover_models()
        except UnscopedSecretError:
            raise
        except Exception as exc:
            logger.warning("Antigravity ACP model discovery failed (%s)", type(exc).__name__)
            return None
        return [row["id"] for row in rows] or None

    def setup_status(self, **_: Any) -> dict[str, Any]:
        """Whether ``agy`` is on PATH and answers an ACP session (spawns the CLI once)."""
        checking_session = False
        try:
            client = self.create_client()
            command = client._acp_command
            if shutil.which(command) is None:
                return {
                    "available": False,
                    "logged_in": False,
                    "detail": f"`{command}` was not found on PATH — install the Antigravity CLI.",
                    "login_command": None,
                }
            checking_session = True
            models = client.list_models()
        except UnscopedSecretError:
            raise
        except Exception as exc:
            # The ACP client raises RuntimeError for its explicit authentication hint.
            if checking_session and type(exc) is RuntimeError and ACP_SIGNIN_HINT in str(exc):
                return {
                    "available": True,
                    "logged_in": False,
                    "detail": ACP_SIGNIN_HINT,
                    "login_command": None,
                }
            logger.warning("Antigravity ACP setup check failed (%s)", type(exc).__name__)
            return {
                "available": None,
                "logged_in": None,
                "detail": f"Antigravity ACP setup check failed ({type(exc).__name__}); "
                          "check the provider configuration and host logs.",
                "login_command": None,
            }
        return {
            "available": True,
            "logged_in": True,
            "detail": f"Antigravity CLI signed in; {len(models)} models advertised.",
            "login_command": None,
        }

    def account_usage_policy(self) -> dict[str, Any]:
        """Query quotas on demand, show low-only chips, and report in /status."""
        return {
            "fetch_mode": "on_demand",
            "display_mode": "low_only",
            "show_in_status": True,
        }

    def fetch_account_usage(
        self, *, base_url: str | None = None, api_key: str | None = None,
    ) -> AccountUsage:
        """Read Antigravity account quota buckets via ``agy usage --json``."""
        del base_url, api_key
        fetched_at = time.time()
        client = self.create_client()
        if client is None:
            return _unavailable_usage(self.name, fetched_at, "Antigravity ACP client is unavailable")
        command = client._acp_command
        env = client._process_env()
        if shutil.which(command, path=env.get("PATH")) is None:
            return _unavailable_usage(self.name, fetched_at, f"`{command}` was not found on PATH")
        try:
            done = subprocess.run(
                [command, "usage", "--json"],
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=_ACCOUNT_USAGE_TIMEOUT_SECONDS,
                check=False,
            )
        except UnscopedSecretError:
            raise
        except subprocess.TimeoutExpired:
            return _unavailable_usage(
                self.name, fetched_at,
                f"agy usage timed out after {_ACCOUNT_USAGE_TIMEOUT_SECONDS:g}s",
            )
        except FileNotFoundError:
            return _unavailable_usage(self.name, fetched_at, f"`{command}` was not found on PATH")
        except OSError:
            return _unavailable_usage(self.name, fetched_at, "agy usage failed to start (OSError)")
        if done.returncode != 0:
            combined = f"{done.stderr or ''}\n{done.stdout or ''}".lower()
            if any(marker in combined for marker in _ACP_UNSIGNED_MARKERS):
                return _unavailable_usage(self.name, fetched_at, ACP_SIGNIN_HINT)
            return _unavailable_usage(self.name, fetched_at, f"agy usage failed (exit {done.returncode})")
        return parse_agy_usage_payload(done.stdout or "", provider=self.name, fetched_at=fetched_at)


_ACCOUNT_USAGE_TIMEOUT_SECONDS = 20.0


def _unavailable_usage(provider: str, fetched_at: float, reason: str) -> AccountUsage:
    return AccountUsage(
        provider=provider,
        title="Antigravity ACP",
        fetched_at=fetched_at,
        unavailable_reason=reason,
    )


def _parse_reset_time(raw: Any) -> float | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def parse_agy_usage_payload(raw_text: str, *, provider: str, fetched_at: float) -> AccountUsage:
    """Parse ``agy usage --json`` output into a public SDK ``AccountUsage`` record."""
    try:
        payload = json.loads(raw_text)
    except (TypeError, ValueError):
        return _unavailable_usage(provider, fetched_at, "agy usage returned invalid JSON")
    if not isinstance(payload, dict):
        return _unavailable_usage(provider, fetched_at, "agy usage returned invalid JSON")
    if str(payload.get("status") or "").strip().upper() != "SUCCESS":
        return _unavailable_usage(provider, fetched_at, "agy usage returned non-success status")
    command = payload.get("command")
    if not isinstance(command, dict) or str(command.get("name") or "").strip() != "usage":
        return _unavailable_usage(provider, fetched_at, "agy usage returned unexpected payload")
    data = command.get("data")
    groups = data.get("groups") if isinstance(data, dict) else None
    if not isinstance(groups, list) or not groups:
        return _unavailable_usage(provider, fetched_at, "agy usage returned no quota groups")
    windows: list[UsageWindow] = []
    for group in groups:
        if not isinstance(group, dict):
            continue
        group_name = str(group.get("name") or "").strip()
        buckets = group.get("buckets")
        if not isinstance(buckets, list):
            continue
        for bucket in buckets:
            if not isinstance(bucket, dict):
                continue
            window_name = str(bucket.get("window") or bucket.get("name") or bucket.get("id") or "").strip()
            if group_name and window_name:
                label = f"{group_name} ({window_name})"
            else:
                label = group_name or window_name or "Quota"
            remaining_raw = bucket.get("remaining_fraction")
            if type(remaining_raw) in (int, float) and math.isfinite(remaining_raw):
                remaining = min(1.0, max(0.0, float(remaining_raw)))
                used_percent: float | None = round((1.0 - remaining) * 100.0, 1)
            else:
                used_percent = None
            windows.append(UsageWindow(
                label=label,
                used_percent=used_percent,
                reset_at=_parse_reset_time(bucket.get("reset_time")),
                detail="",
                scope="model",
            ))
    if not windows:
        return _unavailable_usage(provider, fetched_at, "agy usage returned no quota windows")
    return AccountUsage(
        provider=provider,
        title="Antigravity ACP",
        fetched_at=fetched_at,
        windows=tuple(windows),
    )


def antigravity_acp_profile() -> AntigravityACPProfile:
    """Fresh profile instance for ``antigravity-acp`` (alias ``agy-acp``)."""
    extra: dict[str, Any] = {}
    if (
        "supports_vision_tool_messages" in _profile_field_names()
        and "bridge_image_encoding" not in _acp_field_names()
    ):
        # Cores without embedded-resource MCP image encoding send bare image blocks
        # that agy 1.6.7 drops (#112); fall back to auxiliary vision (session/prompt, PR #5).
        extra["supports_vision_tool_messages"] = False
    return AntigravityACPProfile(
        name="antigravity-acp",
        aliases=("agy-acp",),
        display_name="Antigravity ACP (official CLI)",
        description="Official Antigravity CLI over ACP (agy acp): its agent loop, its model list",
        auth_type="external_process",
        api_mode="chat_completions",
        base_url="acp://antigravity-acp",
        process_command="agy",
        process_args=("acp", "--agent", _BRIDGE_AGENT_NAME) if _bridge_agent_supported() else ("acp",),
        process_command_env_vars=("ANTIGRAVITY_ACP_COMMAND",),
        process_args_env_var="ANTIGRAVITY_ACP_ARGS",
        env_vars=("ANTIGRAVITY_ACP_COMMAND", "ANTIGRAVITY_ACP_ARGS", "ANTIGRAVITY_ACP_MODE",
                  "ANTIGRAVITY_ACP_THOUGHT_LEVEL", "ANTIGRAVITY_ACP_PERMISSION"),
        supports_health_check=False,
        supports_model_listing=False,
        static_models=(),
        fallback_models=(),
        # Legacy direct-OAuth variables, never read here; scrubbed from the ACP
        # child environment if a user still exports them from v2.
        secret_env_vars=("ANTIGRAVITY_CLIENT_ID", "ANTIGRAVITY_CLIENT_SECRET"),
        auth_handler=antigravity_acp_auth_handler,
        use_builtin_acp=True,
        acp_options=_acp_options(),
        **extra,
    )
