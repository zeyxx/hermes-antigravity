"""Offline tests for Antigravity account usage reporting via ``agy usage --json``."""
from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timezone
from unittest.mock import patch

import acp as _acp

_SAMPLE_USAGE_JSON = json.dumps({
    "conversation_id": "",
    "status": "SUCCESS",
    "response": "Quota summary",
    "duration_seconds": 0,
    "num_turns": 0,
    "usage": {
        "input_tokens": 0,
        "output_tokens": 0,
        "thinking_tokens": 0,
        "cache_read_tokens": 0,
        "total_tokens": 0,
    },
    "command": {
        "name": "usage",
        "data": {
            "description": "Account quota overview",
            "groups": [
                {
                    "name": "Gemini Models",
                    "description": "Gemini family",
                    "buckets": [
                        {
                            "id": "gemini-weekly",
                            "name": "Weekly Limit Remaining",
                            "description": "Refreshes soon",
                            "window": "weekly",
                            "remaining_fraction": 0.7132997,
                            "reset_time": "2026-12-31T01:24:02Z",
                        },
                        {
                            "id": "gemini-5h",
                            "name": "Five Hour Limit Remaining",
                            "description": "Refreshes in 4h",
                            "window": "5h",
                            "remaining_fraction": 0.9734855,
                            "reset_time": "2026-12-31T05:38:41Z",
                        },
                    ],
                },
                {
                    "name": "Claude and GPT models",
                    "description": "Third-party models",
                    "buckets": [
                        {
                            "id": "3p-weekly",
                            "name": "Weekly Limit Remaining",
                            "description": "Refreshes next week",
                            "window": "weekly",
                            "remaining_fraction": 0.46946084,
                            "reset_time": "2027-01-06T16:43:47Z",
                        },
                        {
                            "id": "3p-5h",
                            "name": "Five Hour Limit Remaining",
                            "description": "Refreshes in 4h",
                            "window": "5h",
                            "remaining_fraction": 0.549318,
                            "reset_time": "2026-12-31T05:32:13Z",
                        },
                    ],
                },
            ],
        },
    },
})


def test_account_usage_policy_is_on_demand_low_only_in_status():
    profile = _acp.antigravity_acp_profile()
    assert profile.account_usage_policy() == {
        "fetch_mode": "on_demand",
        "display_mode": "low_only",
        "show_in_status": True,
    }


def test_parse_agy_usage_payload_maps_all_dynamic_groups():
    usage = _acp.parse_agy_usage_payload(
        _SAMPLE_USAGE_JSON,
        provider="antigravity-acp",
        fetched_at=1798670000.0,
    )
    assert usage.provider == "antigravity-acp"
    assert usage.title == "Antigravity ACP"
    assert usage.unavailable_reason == ""
    assert len(usage.windows) == 4
    assert usage.windows[0].label == "Gemini Models (weekly)"
    assert usage.windows[0].used_percent == 28.7
    assert usage.windows[0].scope == "model"
    assert usage.windows[0].reset_at == datetime(2026, 12, 31, 1, 24, 2, tzinfo=timezone.utc).timestamp()
    assert usage.windows[1].label == "Gemini Models (5h)"
    assert usage.windows[1].used_percent == 2.7
    assert usage.windows[2].label == "Claude and GPT models (weekly)"
    assert usage.windows[2].used_percent == 53.1
    assert usage.windows[3].label == "Claude and GPT models (5h)"
    assert usage.windows[3].used_percent == 45.1


def test_parse_agy_usage_handles_new_group_and_edge_values():
    raw = json.dumps({
        "status": "SUCCESS",
        "command": {
            "name": "usage",
            "data": {
                "groups": [{
                    "name": "Experimental Pool",
                    "buckets": [
                        {"id": "exp-over", "window": "daily", "remaining_fraction": 1.25, "reset_time": "2026-12-31T03:00:00+02:00"},
                        {"id": "exp-under", "window": "5h", "remaining_fraction": -0.2, "reset_time": "bad-date"},
                        {"id": "exp-bool", "window": "weekly", "remaining_fraction": True, "reset_time": 123},
                        {"id": "exp-missing", "name": "Fallback Label", "remaining_fraction": None},
                    ],
                }],
            },
        },
    })
    usage = _acp.parse_agy_usage_payload(raw, provider="antigravity-acp", fetched_at=100.0)
    assert usage.unavailable_reason == ""
    assert [(w.label, w.used_percent, w.reset_at) for w in usage.windows] == [
        ("Experimental Pool (daily)", 0.0, datetime(2026, 12, 31, 1, 0, 0, tzinfo=timezone.utc).timestamp()),
        ("Experimental Pool (5h)", 100.0, None),
        ("Experimental Pool (weekly)", None, None),
        ("Experimental Pool (Fallback Label)", None, None),
    ]


def test_parse_agy_usage_rejects_bad_payloads_honestly():
    cases = [
        ("not-json{", "invalid JSON"),
        ("[]", "invalid JSON"),
        (json.dumps({"status": "ERROR", "command": {"name": "usage", "data": {"groups": []}}}), "non-success"),
        (json.dumps({"status": "SUCCESS", "command": {"name": "other", "data": {"groups": []}}}), "unexpected"),
        (json.dumps({"status": "SUCCESS", "command": {"name": "usage", "data": {"groups": []}}}), "no quota groups"),
        (json.dumps({"status": "SUCCESS", "command": {"name": "usage", "data": {"groups": [{"name": "Empty", "buckets": []}]}}}), "no quota windows"),
    ]
    for raw, expected in cases:
        usage = _acp.parse_agy_usage_payload(raw, provider="antigravity-acp", fetched_at=100.0)
        assert usage.windows == ()
        assert expected.lower() in usage.unavailable_reason.lower(), (raw, usage.unavailable_reason)


def test_fetch_account_usage_invokes_cli_with_scrubbed_env_and_converts():
    import importlib.util
    import sys
    from pathlib import Path
    from agent.account_usage import render_account_usage_lines
    from agent.account_usage_cache import has_account_usage
    from hermes_cli.plugin_sdk.model_publish import publish_profiles
    from providers.model import usage_snapshot

    repo = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "agy_usage_pkg", repo / "__init__.py", submodule_search_locations=[str(repo)],
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["agy_usage_pkg"] = mod
    published = []
    try:
        spec.loader.exec_module(mod)
        publish_profiles(mod, published.append)
    finally:
        sys.modules.pop("agy_usage_pkg", None)
        for key in [k for k in sys.modules if k.startswith("agy_usage_pkg.")]:
            sys.modules.pop(key, None)
    assert len(published) == 1
    profile = published[0]

    recorded: dict[str, object] = {}

    def fake_run(argv, **kwargs):
        recorded["argv"] = argv
        recorded["kwargs"] = kwargs
        return subprocess.CompletedProcess(argv, 0, stdout=_SAMPLE_USAGE_JSON, stderr="")

    home = os.environ.get("HERMES_HOME", os.environ["HOME"])
    parent_env = {
        "HOME": home,
        "USERPROFILE": home,
        "HERMES_HOME": home,
        "PATH": os.environ.get("PATH", "/usr/bin"),
        "DBUS_SESSION_BUS_ADDRESS": "unix:path=/synthetic-bus",
        "SSH_CONNECTION": "should-not-leak",
        "OPENAI_API_KEY": "secret-should-not-leak",
    }
    with (
        patch.dict(os.environ, parent_env, clear=True),
        patch("shutil.which", return_value="/usr/local/bin/agy"),
        patch("subprocess.run", side_effect=fake_run),
    ):
        usage = profile.fetch_account_usage()

    assert recorded["argv"] == ["agy", "usage", "--json"], recorded
    child_env = recorded["kwargs"]["env"]
    assert child_env.get("DBUS_SESSION_BUS_ADDRESS") == "unix:path=/synthetic-bus", sorted(child_env)
    assert "SSH_CONNECTION" not in child_env, sorted(child_env)
    assert "OPENAI_API_KEY" not in child_env, sorted(child_env)
    assert recorded["kwargs"]["stdin"] is subprocess.DEVNULL
    assert recorded["kwargs"]["timeout"] == 20.0

    snapshot = usage_snapshot("antigravity-acp", usage)
    assert snapshot.available is True
    assert len(snapshot.windows) == 4
    lines = render_account_usage_lines(snapshot, markdown=True)
    rendered = "\n".join(lines)
    assert "Gemini Models (weekly): 71% remaining (29% used)" in rendered, rendered
    assert "Claude and GPT models (5h): 55% remaining (45% used)" in rendered, rendered

    with patch("providers.get_provider_profile", return_value=profile):
        assert has_account_usage("antigravity-acp") is True


def test_fetch_account_usage_failure_modes_never_leak_raw_output():
    profile = _acp.antigravity_acp_profile()
    secret_marker = "private-user@example.invalid"

    with patch("acp.shutil.which", return_value=None):
        missing = profile.fetch_account_usage()
    assert missing.windows == ()
    assert "not found" in missing.unavailable_reason.lower()

    with (
        patch("acp.shutil.which", return_value="/usr/local/bin/agy"),
        patch("acp.subprocess.run", side_effect=subprocess.TimeoutExpired(["agy", "usage", "--json"], 20.0)),
    ):
        timed_out = profile.fetch_account_usage()
    assert timed_out.windows == ()
    assert "timed out" in timed_out.unavailable_reason.lower()

    failed_proc = subprocess.CompletedProcess(["agy", "usage", "--json"], 2, stdout=secret_marker, stderr=secret_marker)
    with (
        patch("acp.shutil.which", return_value="/usr/local/bin/agy"),
        patch("acp.subprocess.run", return_value=failed_proc),
    ):
        failed = profile.fetch_account_usage()
    assert failed.windows == ()
    assert "exit 2" in failed.unavailable_reason.lower()
    assert secret_marker not in failed.unavailable_reason

    unsigned_proc = subprocess.CompletedProcess(["agy", "usage", "--json"], 1, stdout="", stderr="Error: not logged in")
    with (
        patch("acp.shutil.which", return_value="/usr/local/bin/agy"),
        patch("acp.subprocess.run", return_value=unsigned_proc),
    ):
        unsigned = profile.fetch_account_usage()
    assert unsigned.unavailable_reason == _acp.ACP_SIGNIN_HINT


def test_fetch_account_usage_reraises_unscoped_secret_error():
    from hermes_sdk.models import UnscopedSecretError

    profile = _acp.antigravity_acp_profile()
    try:
        with patch.object(profile, "create_client", side_effect=UnscopedSecretError("scoped")):
            profile.fetch_account_usage()
    except UnscopedSecretError:
        return
    raise AssertionError("Expected UnscopedSecretError to propagate")
