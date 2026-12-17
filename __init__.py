"""Google Antigravity inference provider plugin for Hermes Agent.

Credentials live exclusively in Hermes's credential pool; the plugin registers
`hermes auth add antigravity` through its provider profile and never touches a
credential file directly.
"""
from __future__ import annotations

import logging
import sys
from typing import Any

from providers import register_provider
from providers.base import ProviderProfile

try:
    from .auth import (
        AntigravityAuthManager,
        antigravity_auth_handler,
        antigravity_refresh_credential,
        resolve_pool_credential as resolve_pool_credential,
    )
    from .client import AntigravityClient
    from .models import fetch_available_models
except ImportError:
    from auth import (
    AntigravityAuthManager,
    antigravity_auth_handler,
    antigravity_refresh_credential,
    resolve_pool_credential as resolve_pool_credential,
)
    from client import AntigravityClient
    from models import fetch_available_models

logger = logging.getLogger(__name__)

# The plugin delivers inference through ProviderProfile.create_client(). Without that
# hook the core builds its own OpenAI-shaped client and POSTs it to
# daily-cloudcode-pa.googleapis.com, which answers 404 for every turn: the provider
# still appears in `hermes model`, so the failure looks like a broken endpoint rather
# than an incompatible core. See https://github.com/zeyxx/hermes-antigravity/issues/4
MIN_CORE_VERSION = "0.20.0"


def _core_supports_client_factory() -> bool:
    """True when this Hermes core routes inference through ProviderProfile.create_client."""
    return hasattr(ProviderProfile, "create_client")


# Snapshot taken at import time; the gate fires once, when the plugin loads.
_CORE_SUPPORTS_CLIENT_FACTORY = _core_supports_client_factory()
if not _CORE_SUPPORTS_CLIENT_FACTORY:
    logger.error(
        "hermes-antigravity requires Hermes core with ProviderProfile.create_client "
        "(newer than v0.19.0, i.e. >= v%s). Please upgrade Hermes Agent."
        % MIN_CORE_VERSION
    )


def _resolve_pool_credential(prefer_token: str | None = None) -> Any:
    """Resolve pool credential, honoring patches on either module."""
    for mod_name in ("auth",):
        mod = sys.modules.get(mod_name)
        if mod is not None and hasattr(mod, "resolve_pool_credential"):
            try:
                return mod.resolve_pool_credential(prefer_token=prefer_token)
            except TypeError:
                return mod.resolve_pool_credential(prefer_token)
    # Fall back to the name imported into this module (may be patched).
    fn = globals().get("resolve_pool_credential")
    if callable(fn):
        try:
            return fn(prefer_token=prefer_token)
        except TypeError:
            return fn(prefer_token)
    return None


class AntigravityProfile(ProviderProfile):
    """Profile for Google Antigravity / Cloud Code Assist."""

    def create_client(self, **client_kwargs: Any) -> Any:
        """Instantiate AntigravityClient from the leased credential-pool row.

        The core leases the pool bearer into ``api_key``; serving that exact
        row keeps inference on the credential ``auth_handler`` wrote. No
        plugin-side credential store exists.
        """
        leased = _resolve_pool_credential(
            prefer_token=client_kwargs.get("api_key")
            if isinstance(client_kwargs.get("api_key"), str) else None,
        )
        if leased is None:
            raise RuntimeError(
                "Antigravity is not authenticated. Run `hermes auth add antigravity` "
                "to sign in; inference never starts an interactive login."
            )
        return AntigravityClient(
            auth_manager=AntigravityAuthManager(
                credentials=leased,
                account_id=leased.get("account_id"),
            )
        )

    def fetch_models(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 8.0,
    ) -> list[str]:
        """Fetch only models confirmed by the live Antigravity catalog.

        ``api_key`` (the pool bearer the core passes) wins; otherwise lease
        the pool's selected row.
        """
        del base_url
        leased = _resolve_pool_credential(
            prefer_token=api_key if isinstance(api_key, str) else None)
        if leased is None:
            logger.debug(
                "fetch_models: no usable credential-pool row; run `hermes auth add antigravity`")
            return []
        try:
            return fetch_available_models(
                leased["access_token"], leased["project_id"], timeout=timeout)
        except Exception as exc:
            logger.debug("fetch_models failed: %s", exc)
            return []


def _profile_kwargs() -> dict[str, Any]:
    """Keyword args for AntigravityProfile, compatible with old and new cores.

    ``env_sources_last`` only exists on cores with the pool-priority hook;
    older cores ignore pool order via ``getattr`` defaults, so omitting the
    flag there degrades to default ordering instead of refusing to load.
    """
    kwargs: dict[str, Any] = {}
    try:
        from dataclasses import fields as _fields

        names = {f.name for f in _fields(ProviderProfile)}
    except Exception:
        names = set()
    if "env_sources_last" in names:
        kwargs["env_sources_last"] = True
    return kwargs


antigravity = AntigravityProfile(
    name="antigravity",
    aliases=("google-antigravity", "agy", "cloudcode", "google-code-assist", "gemini-oauth", "google-oauth"),
    display_name="Google Antigravity",
    description="Google Antigravity / Cloud Code Assist (Gemini 2.5/3.x, Claude Sonnet)",
    signup_url="https://antigravity.google/",
    # Every name here is read by the repo code (auth.py client overrides,
    # quota.py warning threshold); declaring exactly the read set keeps the
    # manifest honest for `hermes plugins capabilities` and the catalog entry
    # (rule 5). The parity test enforces this against the repo root.
    env_vars=(
        "ANTIGRAVITY_CLIENT_ID",
        "ANTIGRAVITY_CLIENT_SECRET",
        "ANTIGRAVITY_QUOTA_WARN_AT",
        "ANTIGRAVITY_HEADLESS",
        "ANTIGRAVITY_MANUAL",
        "ANTIGRAVITY_AUTH_CODE",
        "ANTIGRAVITY_QR_OUT",
    ),
    base_url="https://daily-cloudcode-pa.googleapis.com",
    # OAuth provider with provider-owned auth hooks. The core mirrors OAuth-shaped
    # plugin profiles into PROVIDER_REGISTRY under the auth_type they declare and
    # routes `hermes auth add` through auth_handler; no api_key masquerade needed.
    auth_type="oauth_external",
    # Google exposes no REST /models here (catalog is fetchAvailableModels);
    # opt out of the core's /models health probe instead of 404ing in doctor.
    supports_health_check=False,
    supports_vision=True,
    supports_vision_tool_messages=True,
    default_max_tokens=65536,
    default_aux_model="gemini-3.8-flash-tiered",
    # Antigravity's live catalog is authoritative.  Do not merge stale static
    # IDs into the picker when discovery is unavailable or changes upstream.
    fallback_models=(),
    # Public surface for `hermes auth add|status|logout|refresh antigravity`.
    # auth_handler owns `add` (the PKCE login has no core token endpoint);
    # status and logout are served from the credential pool it fills, and
    # refresh_credential lets the pool rotate the token pair on its own
    # schedule. Declaring these is what keeps the plugin off the core's private
    # tables, which catalog admission rule 9 refuses.
    auth_handler=antigravity_auth_handler,
    refresh_credential=antigravity_refresh_credential,
    # ANTIGRAVITY_ACCESS_TOKEN / ANTIGRAVITY_PROJECT_ID are direct-API fallbacks: provider-owned
    # OAuth accounts must be selected before them (on cores without the
    # pool-priority hook this is default pool order; see _profile_kwargs).
    **_profile_kwargs(),
)

register_provider(antigravity)

logger.debug("Antigravity auth surfaces declared on the provider profile")

# Opt-in second provider: the official Antigravity CLI over ACP (`agy acp`). Guarded on
# `agent.acp_client`, which exists from Hermes core v0.22.6 only; on older cores the import
# yields None and only the direct-OAuth provider above registers.
try:
    from .acp import ACPClient as _ACPClientBase, antigravity_acp_profile
except ImportError:
    from acp import ACPClient as _ACPClientBase, antigravity_acp_profile

if _ACPClientBase is not None:
    antigravity_acp = antigravity_acp_profile()
    register_provider(antigravity_acp)


