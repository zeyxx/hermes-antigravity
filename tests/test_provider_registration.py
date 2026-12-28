"""ACP-only registration guards (v3.0.0): no direct provider, no env secret reads."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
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


def test_antigravity_forwards_dbus_without_ssh_markers():
    from hermes_cli.plugin_sdk.model_publish import publish_profiles
    from hermes_sdk.models import AcpOptions
    from hermes_sdk.providers import ProviderProfile

    profiles = []
    publish_profiles(_load_repo_package("agy_dbus_probe"), profiles.append)
    client = profiles[0].create_client(acp_command="agy", acp_args=["acp"])
    other = ProviderProfile(
        name="other-acp", auth_type="external_process", use_builtin_acp=True,
        process_command="other", acp_options=AcpOptions(),
    ).create_client()
    address = "unix:path=/nonexistent/antigravity-test-bus"
    home = os.environ["HERMES_HOME"]
    parent = {"HOME": home, "USERPROFILE": home, "HERMES_HOME": home,
              "DBUS_SESSION_BUS_ADDRESS": address, "SSH_CONNECTION": "test-only", "SSH_AUTH_SOCK": "test-only"}
    with patch.dict(os.environ, parent, clear=True):
        child = client._process_env()
        assert child.get("DBUS_SESSION_BUS_ADDRESS") == address
        assert "SSH_CONNECTION" not in child
        assert "SSH_AUTH_SOCK" not in child
        assert "DBUS_SESSION_BUS_ADDRESS" not in other._process_env()
        code = (
            "import json,os; print(json.dumps({"
            "'dbus': os.environ.get('DBUS_SESSION_BUS_ADDRESS') == " + repr(address) + ","
            "'ssh': any(k in os.environ for k in ('SSH_CONNECTION','SSH_AUTH_SOCK'))}))"
        )
        probe = subprocess.run([sys.executable, "-c", code], env=child, capture_output=True, text=True, check=True)
        assert json.loads(probe.stdout) == {"dbus": True, "ssh": False}
    with patch.dict(os.environ, {"HOME": home, "USERPROFILE": home, "HERMES_HOME": home}, clear=True):
        assert "DBUS_SESSION_BUS_ADDRESS" not in client._process_env()


def test_antigravity_spawn_receives_only_declared_bus_context():
    from hermes_cli.plugin_sdk.model_publish import publish_profiles

    profiles = []
    publish_profiles(_load_repo_package("agy_spawn_probe"), profiles.append)
    code = (
        "import json,os; print(json.dumps({"
        "'bus': os.environ.get('DBUS_SESSION_BUS_ADDRESS') == 'unix:path=/synthetic',"
        "'ssh': any(k in os.environ for k in ('SSH_CONNECTION','SSH_AUTH_SOCK')),"
        "'key': 'OPENAI_API_KEY' in os.environ}))"
    )
    home = os.environ["HERMES_HOME"]
    parent = {"HOME": home, "USERPROFILE": home, "HERMES_HOME": home,
              "DBUS_SESSION_BUS_ADDRESS": "unix:path=/synthetic", "SSH_CONNECTION": "marker",
              "SSH_AUTH_SOCK": "marker", "OPENAI_API_KEY": "synthetic"}
    with patch.dict(os.environ, parent, clear=True):
        client = profiles[0].create_client(acp_command=sys.executable, acp_args=["-c", code])
        proc = client._spawn()
        try:
            stdout, _ = proc.communicate(timeout=10)
            assert proc.returncode == 0
            assert json.loads(stdout) == {"bus": True, "ssh": False, "key": False}
        finally:
            client.close()


def test_antigravity_forwards_file_token_storage_without_ssh_markers():
    """The agy file-token opt-in is declared, profile-scoped, and keeps SSH markers out."""
    from ruamel.yaml import YAML
    from hermes_cli.plugin_sdk.model_publish import publish_profiles
    from hermes_sdk.models import AcpOptions
    from hermes_sdk.providers import ProviderProfile

    manifest = YAML(typ="safe").load((ROOT / "plugin.yaml").read_text(encoding="utf-8"))
    assert "AGY_CLI_FORCE_FILE_TOKEN_STORAGE" in manifest["optional_env"]
    assert not any(name.startswith("SSH") for name in manifest["optional_env"])

    profiles = []
    publish_profiles(_load_repo_package("agy_file_storage_probe"), profiles.append)
    client = profiles[0].create_client(acp_command="agy", acp_args=["acp"])
    other = ProviderProfile(
        name="other-acp", auth_type="external_process", use_builtin_acp=True,
        process_command="other", acp_options=AcpOptions(),
    ).create_client()
    home = os.environ["HERMES_HOME"]
    parent = {"HOME": home, "USERPROFILE": home, "HERMES_HOME": home,
              "AGY_CLI_FORCE_FILE_TOKEN_STORAGE": "true",
              "SSH_CONNECTION": "test-only", "SSH_AUTH_SOCK": "test-only"}
    with patch.dict(os.environ, parent, clear=True):
        child = client._process_env()
        assert child.get("AGY_CLI_FORCE_FILE_TOKEN_STORAGE") == "true"
        assert "SSH_CONNECTION" not in child
        assert "SSH_AUTH_SOCK" not in child
        assert "AGY_CLI_FORCE_FILE_TOKEN_STORAGE" not in other._process_env()
        code = (
            "import json,os; print(json.dumps({"
            "'forced': os.environ.get('AGY_CLI_FORCE_FILE_TOKEN_STORAGE') == 'true',"
            "'ssh': any(k in os.environ for k in ('SSH_CONNECTION','SSH_AUTH_SOCK'))}))"
        )
        probe = subprocess.run([sys.executable, "-c", code], env=child, capture_output=True, text=True, check=True)
        assert json.loads(probe.stdout) == {"forced": True, "ssh": False}
    with patch.dict(os.environ, {"HOME": home, "USERPROFILE": home, "HERMES_HOME": home}, clear=True):
        child = client._process_env()
        assert child.get("DBUS_SESSION_BUS_ADDRESS") is None
        assert "AGY_CLI_FORCE_FILE_TOKEN_STORAGE" not in child


def test_antigravity_spawn_uses_only_the_serving_profile_bus():
    import tempfile
    from agent.runtime_scope import bind_state, scope_for_profile
    from agent.secret_scope import reset_multiplex_context, set_multiplex_context
    from hermes_cli.plugin_sdk.model_publish import publish_profiles

    profiles = []
    publish_profiles(_load_repo_package("agy_multiplex_probe"), profiles.append)
    code = "import json,os; print(json.dumps(os.environ.get('DBUS_SESSION_BUS_ADDRESS')))"
    token = set_multiplex_context(True)
    try:
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/launch"}):
            for name, secrets, expected in (
                ("a", {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/profile-a"}, "unix:path=/profile-a"),
                ("b", {}, None),
            ):
                with bind_state(scope_for_profile(Path(root) / name), secrets=secrets, terminal=False):
                    client = profiles[0].create_client(acp_command=sys.executable, acp_args=["-c", code])
                    proc = client._spawn()
                    try:
                        stdout, _ = proc.communicate(timeout=10)
                        assert proc.returncode == 0
                        assert json.loads(stdout) == expected
                    finally:
                        client.close()
    finally:
        reset_multiplex_context(token)


def test_antigravity_spawn_uses_only_the_serving_profile_file_token_opt_in():
    import tempfile
    from agent.runtime_scope import bind_state, scope_for_profile
    from agent.secret_scope import reset_multiplex_context, set_multiplex_context
    from hermes_cli.plugin_sdk.model_publish import publish_profiles

    profiles = []
    publish_profiles(_load_repo_package("agy_multiplex_file_probe"), profiles.append)
    code = "import json,os; print(json.dumps(os.environ.get('AGY_CLI_FORCE_FILE_TOKEN_STORAGE')))"
    token = set_multiplex_context(True)
    try:
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"AGY_CLI_FORCE_FILE_TOKEN_STORAGE": "launch"}):
            for name, secrets, expected in (
                ("a", {"AGY_CLI_FORCE_FILE_TOKEN_STORAGE": "true"}, "true"),
                ("b", {}, None),
            ):
                with bind_state(scope_for_profile(Path(root) / name), secrets=secrets, terminal=False):
                    client = profiles[0].create_client(acp_command=sys.executable, acp_args=["-c", code])
                    proc = client._spawn()
                    try:
                        stdout, _ = proc.communicate(timeout=10)
                        assert proc.returncode == 0
                        assert json.loads(stdout) == expected
                    finally:
                        client.close()
    finally:
        reset_multiplex_context(token)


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
