"""ACP provider — the official Antigravity CLI (``agy acp``) for Hermes Agent.

This is the plugin's only provider, ``antigravity-acp`` (alias ``agy-acp``). It
drives the official Antigravity CLI over the Agent Client Protocol through the
public Hermes Python SDK's built-in ACP client. The direct-OAuth transport was
removed in v3.0.0 because it impersonated Google's official client and led to
account bans.

Measured behaviour (issue #61, ``agy`` 1.5.30 → 1.5.32) is recorded in
``docs/measurements/2026-12-16-agy-acp.md``; end-to-end Hermes relay runs are
in ``docs/measurements/2026-12-17-hermes-acp-relay.md``. Under ACP the CLI
owns the agent loop. The current Hermes core forwards the conversation and
Hermes tool schemas as prompt text and parses ``<tool_call>`` blocks back into
Hermes tool calls; when ``agy`` uses a native gated tool instead, the core
answers ``session/request_permission`` with ``cancelled``. Each turn spawns a
process.
"""
from __future__ import annotations

import shlex
import shutil
from typing import Any

from hermes_sdk.models import AcpOptions
from hermes_sdk.providers import ProviderProfile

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
        text = (stderr_text or "").lower()
        if any(marker in text for marker in _ACP_UNSIGNED_MARKERS):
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
        return client

    def discover_models(self, **_: Any) -> list[dict[str, Any]]:
        """Live models advertised by ``session/new``.

        ``[]`` (not ``None``) on failure: ``static_models`` and ``fallback_models`` are
        deliberately empty, so a broken CLI never resurrects curated ids.
        """
        try:
            models = self.create_client().list_models()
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
        client = self.create_client()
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
        env_vars=("ANTIGRAVITY_ACP_COMMAND", "ANTIGRAVITY_ACP_ARGS"),
        supports_health_check=False,
        supports_model_listing=False,
        static_models=(),
        fallback_models=(),
        # Legacy direct-OAuth variables, never read here; scrubbed from the ACP
        # child environment if a user still exports them from v2.
        secret_env_vars=("ANTIGRAVITY_CLIENT_ID", "ANTIGRAVITY_CLIENT_SECRET"),
        auth_handler=antigravity_acp_auth_handler,
        use_builtin_acp=True,
        acp_options=AcpOptions(),
    )
