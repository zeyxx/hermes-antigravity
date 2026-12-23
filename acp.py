"""ACP provider — the official Antigravity CLI (``agy acp``) for Hermes Agent.

This is the plugin's only provider, ``antigravity-acp`` (alias ``agy-acp``). It
drives the official Antigravity CLI over the Agent Client Protocol through the
Hermes core's ``agent.acp_client.ACPClient``; the direct-OAuth transport was
removed in v3.0.0 because it impersonated Google's official client and led to
account bans.

Measured behaviour (issue #61, ``agy`` 1.5.30 → 1.5.32) is recorded in
``docs/measurements/2026-12-16-agy-acp.md``; end-to-end Hermes relay runs are
in ``docs/measurements/2026-12-17-hermes-acp-relay.md``. Under ACP the CLI
owns the agent loop. The current Hermes core forwards the conversation and
Hermes tool schemas as prompt text and parses ``<tool_call>`` blocks back into
Hermes tool calls; when ``agy`` uses a native gated tool instead, the core
answers ``session/request_permission`` with ``cancelled`` unless
``ANTIGRAVITY_ACP_PERMISSION=allow-once`` selects the offered ``allow_once``
option (``allow_always`` is never selected). Each turn spawns a process.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
from types import SimpleNamespace
from typing import Any

from providers.base import ProviderProfile

logger = logging.getLogger(__name__)

try:
    # ``agent.acp_client`` exists from Hermes core v0.22.6 only; older cores
    # fail this import and __init__.py registers no provider.
    from agent.acp_client import ACPClient
except ImportError:  # pragma: no cover - exercised by test_acp_profile_absent_when_core_lacks_acp_client
    ACPClient = None  # type: ignore[assignment,misc]

try:
    from agent.acp_openai_bridge import (
        completion_to_stream_chunks,
        extract_tool_calls_from_text,
        render_tool_bridge_sections,
    )
except ImportError:  # pragma: no cover - core older than the bridge helpers
    completion_to_stream_chunks = None  # type: ignore[assignment]
    extract_tool_calls_from_text = None  # type: ignore[assignment]
    render_tool_bridge_sections = None  # type: ignore[assignment]

ACP_SIGNIN_HINT = (
    "antigravity-acp has no Hermes-side sign-in: the official Antigravity CLI owns it. "
    "Run `agy login` in a terminal to sign in, then use the provider."
)
_ACP_UNSIGNED_MARKERS = ("not logged in", "sign in", "sign-in", "login", "unauthenticated")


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


# ── Event-aware prompt rendering (plugin-owned) ──────────────────────────────
# Hermes core flattens the conversation into one text prompt for ACP agents:
# assistant tool_calls are dropped, Hermes internal events (async delegation
# completions, compaction notices) are labelled like user turns, and the
# delegate_task dispatch note tells the model results arrive only after the
# turn ends. An agent CLI reading that blob keeps answering that subagents are
# still running even with the completed batch in the transcript (measured
# 2026-12-21: deleg_6cd7addd). This renderer fixes the prompt text only; the
# Hermes core stays untouched.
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


def _render_content(content: Any) -> str:
    """Mirror the core text-part extraction (non-text parts are still dropped)."""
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
    if render_tool_bridge_sections is not None:
        sections.extend(render_tool_bridge_sections(tools, tool_choice))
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


if ACPClient is not None:

    class AntigravityACPClient(ACPClient):
        """Hermes ACP client wired to the official Antigravity CLI (``agy acp``)."""

        default_command = "agy"
        default_args = ("acp",)
        command_env_vars = ("ANTIGRAVITY_ACP_COMMAND",)
        args_env_var = "ANTIGRAVITY_ACP_ARGS"
        mode_env_var = "ANTIGRAVITY_ACP_MODE"
        thought_level_env_var = "ANTIGRAVITY_ACP_THOUGHT_LEVEL"
        permission_env_var = "ANTIGRAVITY_ACP_PERMISSION"
        marker_base_url = "acp://antigravity-acp"
        placeholder_model = "acp"
        label = "Antigravity ACP"
        missing_command_hint = (
            "Install the official Antigravity CLI (agy) or set ANTIGRAVITY_ACP_COMMAND."
        )
        auth_required_hint = ACP_SIGNIN_HINT
        unsupported_transport_hint = (
            "Point this provider at an `agy` build whose `agy acp` subcommand exists."
        )

        def _create_chat_completion(
            self, *, model: str | None = None, messages: list[dict[str, Any]] | None = None, timeout: Any = None,
            tools: list[dict[str, Any]] | None = None, tool_choice: Any = None, stream: bool = False, **kwargs: Any,
        ) -> Any:
            """Core ACP call with the plugin's event-aware prompt renderer.

            Only the prompt text differs from ``ACPClient._create_chat_completion``:
            tool calls carry their arguments, Hermes internal events are not labelled as
            user turns, and finished background delegations get an authoritative state
            block. Falls back to the core method when the bridge helpers are unavailable.
            """
            if (extract_tool_calls_from_text is None or render_tool_bridge_sections is None
                    or completion_to_stream_chunks is None):
                return super()._create_chat_completion(
                    model=model, messages=messages, timeout=timeout, tools=tools,
                    tool_choice=tool_choice, stream=stream, **kwargs)
            prompt_text = render_prompt(messages or [], model=model, tools=tools, tool_choice=tool_choice)
            timeout_seconds = _acp_timeout(timeout)
            can_stream = getattr(self, "_can_stream_prompt", None)
            streamer = getattr(self, "_stream_chat_completion", None)
            if stream and callable(can_stream) and can_stream() and callable(streamer):
                return streamer(prompt_text=prompt_text, model=model, timeout_seconds=timeout_seconds)
            turn_usage = getattr(self, "_turn_usage", None)
            if turn_usage is not None:
                turn_usage.value = None
            response_text, reasoning = self._run_prompt(
                prompt_text, timeout_seconds=timeout_seconds, model=model)
            tool_calls, cleaned_text = extract_tool_calls_from_text(response_text)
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
            return completion_to_stream_chunks(completion) if stream else completion

        def model_entry_disabled(self, entry: dict[str, Any]) -> bool:
            """``_meta.disabled`` entries are unavailable to this account."""
            meta = entry.get("_meta")
            return bool(entry.get("disabled") or (isinstance(meta, dict) and meta.get("disabled")))

        def early_exit_error(self, stderr_text: str) -> str | None:
            """Name the sign-in fix when the CLI exits before answering, signed out.

            The unsigned-CLI stderr wording has not been measured yet (open question in the
            decision record); common sign-in words stand in for it.
            """
            text = (stderr_text or "").lower()
            if any(marker in text for marker in _ACP_UNSIGNED_MARKERS):
                return f"{self.label}: {ACP_SIGNIN_HINT}"
            return None

    class AntigravityACPProfile(ProviderProfile):
        """Primary profile: the official Antigravity CLI over ACP (``agy acp``)."""

        def create_client(self, **client_kwargs: Any) -> Any:
            """Return the ACP client. The core passes the resolved command/args in kwargs."""
            return AntigravityACPClient(**client_kwargs)

        def discover_models(self, **_: Any) -> list[dict[str, Any]]:
            """Live models advertised by ``session/new``.

            ``[]`` (not ``None``) on failure: ``static_models`` and ``fallback_models`` are
            deliberately empty, so a broken CLI never resurrects curated ids.
            """
            try:
                models = AntigravityACPClient().list_models()
            except Exception:
                return []
            return [{"id": model_id, "label": model_id} for model_id in models]

        def fetch_models(self, **_: Any) -> list[str] | None:
            """Live catalog for Hermes' picker (``/model`` and Desktop), via ``session/new``."""
            try:
                rows = self.discover_models()
            except Exception:
                return None
            return [row["id"] for row in rows] or None

        def setup_status(self, **_: Any) -> dict[str, Any]:
            """Whether ``agy`` is on PATH and answers an ACP session (spawns the CLI once)."""
            client = AntigravityACPClient()
            command = client._acp_command
            if shutil.which(command) is None:
                return {
                    "available": False,
                    "logged_in": False,
                    "detail": f"`{command}` was not found on PATH — install the Antigravity CLI.",
                    "login_command": None,
                }
            try:
                models = client.list_models()
            except Exception as exc:
                return {
                    "available": True,
                    "logged_in": False,
                    "detail": f"{ACP_SIGNIN_HINT} ({exc})",
                    "login_command": None,
                }
            return {
                "available": True,
                "logged_in": True,
                "detail": f"Antigravity CLI signed in; {len(models)} models advertised.",
                "login_command": None,
            }

    def antigravity_acp_profile() -> AntigravityACPProfile:
        """Fresh profile instance for ``antigravity-acp`` (alias ``agy-acp``)."""
        return AntigravityACPProfile(
            name="antigravity-acp",
            aliases=("agy-acp",),
            display_name="Antigravity ACP (official CLI)",
            description="Official Antigravity CLI over ACP (agy acp): its agent loop, its model list",
            auth_type="external_process",
            api_mode="chat_completions",
            base_url="acp://antigravity-acp",
            process_command="agy",
            process_args=("acp",),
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
        )

else:  # pragma: no cover - old core without agent.acp_client
    def antigravity_acp_profile():  # type: ignore[misc]
        raise RuntimeError("agent.acp_client is not available in this Hermes core")
