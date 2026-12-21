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

import shutil
from typing import Any

from providers.base import ProviderProfile

try:
    # ``agent.acp_client`` exists from Hermes core v0.22.6 only; older cores
    # fail this import and __init__.py registers no provider.
    from agent.acp_client import ACPClient
except ImportError:  # pragma: no cover - exercised by test_acp_profile_absent_when_core_lacks_acp_client
    ACPClient = None  # type: ignore[assignment,misc]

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


if ACPClient is not None:

    class AntigravityACPClient(ACPClient):
        """Hermes ACP client wired to the official Antigravity CLI (``agy acp``)."""

        default_command = "agy"
        default_args = ("acp",)
        command_env_vars = ("ANTIGRAVITY_ACP_COMMAND",)
        args_env_var = "ANTIGRAVITY_ACP_ARGS"
        mode_env_var = "ANTIGRAVITY_ACP_MODE"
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
                      "ANTIGRAVITY_ACP_PERMISSION"),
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
