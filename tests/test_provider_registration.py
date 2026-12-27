"""ACP-only registration guards (v3.0.0): no direct provider, no env secret reads."""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def _load_repo_package(name: str = "acp_only_probe"):
    """Load the repo __init__.py as a package (relative imports resolved)."""
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop(name, None)
    return mod


def test_only_the_acp_provider_is_published():
    from hermes_cli.plugin_sdk.model_publish import publish_profiles

    mod = _load_repo_package()
    assert getattr(mod, "antigravity", None) is None, "direct provider must stay removed"
    published = []
    publish_profiles(mod, published.append)
    assert len(published) == 1
    profile = published[0]
    assert profile.name == "antigravity-acp"
    assert "agy-acp" in profile.aliases
    assert profile.auth_type == "external_process"
    assert profile.process_command == "agy"
    assert profile.use_builtin_acp is True


def test_dbus_address_reaches_only_the_antigravity_acp_child():
    from hermes_cli.plugin_sdk.model_host import process_env
    from hermes_cli.plugin_sdk.model_publish import publish_profiles

    profiles = []
    publish_profiles(_load_repo_package("agy_dbus_probe"), profiles.append)
    client = profiles[0].create_client(acp_command="agy", acp_args=["acp"])
    # Use a synthetic address without opening any D-Bus connection.
    address = "unix:path=/nonexistent/antigravity-test-bus"
    with patch.dict(os.environ, {"DBUS_SESSION_BUS_ADDRESS": address, "SSH_CONNECTION": "test-only"}):
        child = client._process_env()
        assert child.get("DBUS_SESSION_BUS_ADDRESS") == address, "Antigravity child did not inherit the session bus address"
        assert "SSH_CONNECTION" not in child
        assert "DBUS_SESSION_BUS_ADDRESS" not in process_env((), None)
    with patch.dict(os.environ):
        os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
        assert "DBUS_SESSION_BUS_ADDRESS" not in client._process_env()


def test_plugin_code_reads_no_environment_secrets():
    """No plugin module may read credentials from os.environ (rule 11).

    The ACP path delegates every environment read to the Hermes core's ACP
    client; the plugin only declares command/args env names on the profile.
    """
    offenders = []
    for source in sorted(ROOT.glob("*.py")):
        text = source.read_text(encoding="utf-8")
        if "os.environ" in text or "os.getenv" in text:
            offenders.append(source.name)
    assert offenders == [], f"environment reads in plugin modules: {offenders}"


def test_pyproject_does_not_opt_into_workspace_packaging():
    """Keep PM from installing a second, entry-point copy of the plugin.

    A build-system table makes Hermes's plugin manager install the repo as a
    workspace package (entry point ``antigravity``) alongside the cloned
    directory (``model-providers/antigravity``), listing it twice.
    """
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "[build-system]" not in text
    assert 'antigravity = "hermes_antigravity"' in text


def test_removed_direct_modules_are_absent():
    for name in (
        "accounts.py", "auth.py", "client.py", "models.py", "quota.py",
        "translator.py", "_qrgen.py", "transport_contract.json", "UPSTREAM_DRIFT.md",
    ):
        assert not (ROOT / name).exists(), f"direct artifact still present: {name}"
