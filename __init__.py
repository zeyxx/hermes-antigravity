"""Google Antigravity ACP provider plugin for Hermes Agent.

The plugin exposes only the official Antigravity CLI (``agy acp``) through
Hermes's public ACP client. The legacy direct-OAuth / Cloud Code Assist
transport was removed in v3.0.0: it impersonated Google's official client and
led to account bans. This plugin stores and reads no credential; ``agy`` owns
its own sign-in.
"""
from __future__ import annotations

import logging

from providers import register_provider

logger = logging.getLogger(__name__)

MIN_CORE_VERSION = "0.22.6"

try:
    from .acp import ACPClient as _ACPClientBase, antigravity_acp_profile
except ImportError:
    from acp import ACPClient as _ACPClientBase, antigravity_acp_profile

if _ACPClientBase is None:
    logger.error(
        "hermes-antigravity requires Hermes core with agent.acp_client "
        "(Hermes >= v%s). Please upgrade Hermes Agent.",
        MIN_CORE_VERSION,
    )
else:
    antigravity_acp = antigravity_acp_profile()
    register_provider(antigravity_acp)
    logger.debug("Antigravity ACP provider registered")
