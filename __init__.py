"""Google Antigravity ACP provider plugin for Hermes Agent.

The plugin exposes only the official Antigravity CLI (``agy acp``) through the
public Hermes Python SDK. The legacy direct-OAuth / Cloud Code Assist transport
was removed in v3.0.0: it impersonated Google's official client and led to
account bans. This plugin stores and reads no credential; ``agy`` owns its own
sign-in.
"""
from __future__ import annotations

from hermes_sdk import Plugin

from .acp import antigravity_acp_profile

plugin = Plugin()


def build_profile(services: object) -> object:
    """SDK model-provider factory: keep the profile's declared-env reader bound."""
    profile = antigravity_acp_profile()
    profile.services = services
    # Declare the ACP child's process context: the session bus and agy's opt-in
    # file-token selector. SSH markers and credentials are never forwarded.
    profile.acp_keep_env = (
        "DBUS_SESSION_BUS_ADDRESS",
        "AGY_CLI_FORCE_FILE_TOKEN_STORAGE",
    )
    return profile


plugin.model_provider(build_profile)
