"""ACP-only registration guards (v3.0.0): no direct provider, no env secret reads."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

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
