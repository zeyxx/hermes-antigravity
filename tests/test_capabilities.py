"""Capability declaration guards: what the bridge claims must be explicit and consistent."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import acp as _acp

ROOT = Path(__file__).resolve().parents[1]
_ALLOWED = {"supported", "conditional", "unsupported"}
_REQUIRED = {
    "model_catalog", "model_selection", "usage_reporting", "streaming_direct",
    "streaming_agent_turns", "session_reuse", "session_mode", "thought_level",
    "permission_requests", "tool_bridge", "subagent_delegation_events", "fs_bridge",
    "native_agy_tools", "session_load_resume", "session_cancel", "terminal_capability",
    "image_input", "slash_commands",
}


def _declaration() -> dict:
    return json.loads((ROOT / "capabilities.json").read_text(encoding="utf-8"))


def test_capability_declaration_shape():
    doc = _declaration()
    assert doc["schema"] == "hermes-antigravity.capabilities/v1"
    assert doc["provider"] == "antigravity-acp"
    assert doc["variant"] == "fork/talaria"
    assert doc["paired_core"]["branch"] == "talaria/dev"
    features = doc["features"]
    assert _REQUIRED <= features.keys(), f"undeclared features: {_REQUIRED - features.keys()}"
    for name, feature in features.items():
        assert feature["status"] in _ALLOWED, f"{name}: invalid status {feature['status']!r}"
        assert str(feature.get("note") or "").strip(), f"{name}: missing note"
        if feature["status"] == "conditional":
            assert str(feature.get("requires") or "").strip(), f"{name}: conditional without requires"


def test_declared_env_vars_are_registered_on_the_profile():
    doc = _declaration()
    declared = {feature["env"] for feature in doc["features"].values() if feature.get("env")}
    assert declared == {
        "ANTIGRAVITY_ACP_MODE", "ANTIGRAVITY_ACP_THOUGHT_LEVEL", "ANTIGRAVITY_ACP_PERMISSION",
    }
    if not hasattr(_acp, "antigravity_acp_profile"):
        return
    profile = _acp.antigravity_acp_profile()
    missing = declared - set(profile.env_vars)
    assert not missing, f"env vars declared in capabilities.json but not on the profile: {sorted(missing)}"


def test_image_input_declaration_is_conditional_on_bridge_and_peer_capability():
    feature = _declaration()["features"]["image_input"]
    assert feature["status"] == "conditional"
    requires = feature["requires"].lower()
    note = feature["note"].lower()
    assert "bridge" in requires
    assert "promptcapabilities.image" in requires
    assert "model" in requires
    assert "non-bridge" in note
    assert "text" in note
    assert "promptcapabilities.image" in note


def test_capabilities_tool_prints_the_same_declaration():
    done = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "capabilities.py"), "--json"],
        capture_output=True, text=True, timeout=30,
    )
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == _declaration()
