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
    # Let the official ACP child reach a session keyring without inheriting the shell environment.
    profile.acp_keep_env = ("DBUS_SESSION_BUS_ADDRESS",)
    return profile


plugin.model_provider(build_profile)
