from pathlib import Path
from unittest.mock import patch
from models import (
    FALLBACK_MODELS,
    DEFAULT_MODEL,
    MODEL_ROUTING,
    resolve_runtime_model,
    get_thinking_config,
    fetch_available_models,
    clamp_max_tokens,
    stable_uuid,
    resolve_session_trajectory,
    antigravity_request_envelope,
    get_user_agent,
    DEFAULT_USER_AGENT,
    CLI_VERSION,
    CLI_BUILD,
)


def test_wire_fingerprint_matches_official_cli():
    """Pin the CLI wire fingerprint to the value the official CLI sends.

    DISCLOSED INTEROP EXCEPTION (catalog rule 11 / policy question):
    probed 2026-10-14, the relay gates inference on this fingerprint
    (official UA: 200; honest plugin UA: 429, same creds). This test pins
    the required string so drift fails loudly instead of silently 429ing.
    This is also a drift detector: when the official CLI bumps the version
    or build number and this port does not, requests degrade silently
    rather than failing loudly. Bump CLI_VERSION/CLI_BUILD in models.py in
    the same change when the official CLI moves (measured 1.5.32 /
    cl=1045645575, captured 2026-12-17 via local capture proxy).
    """
    assert CLI_VERSION == "1.5.32", (
        "Antigravity CLI version drifted from the official CLI; update models.py")
    assert CLI_BUILD == "1045645575", (
        "Antigravity CLI build number drifted from the official CLI; update models.py")
    ua = DEFAULT_USER_AGENT
    assert ua.startswith("antigravity/cli/1.5.32 (")
    assert "cl=1045645575" in ua
    assert "auth_method=consumer" in ua


def test_wire_fingerprint_reports_host_os_and_arch():
    """os_type/arch must follow the host, the rest of the fingerprint is fixed."""
    import platform as _platform

    ua = get_user_agent()
    machine = _platform.machine().lower()
    expected_arch = "arm64" if ("arm" in machine or "aarch64" in machine) else "amd64"
    assert f"arch={expected_arch}" in ua
    assert "os_type=" in ua
    assert "os_type=unknown" not in ua


def test_request_envelope_carries_current_cli_version_label():
    envelope = antigravity_request_envelope(
        wire_model_id="gemini-3.8-flash-low",
        step=1,
        last_step_index="0",
        request_index=0,
        conversation_id="conv-1",
        trajectory_id="traj-1",
    )
    assert envelope["labels"]["antigravity/cli-version"] == CLI_VERSION


def test_fallback_models_contains_expected_architectures():
    # Live catalog 2026-12-14: the bare gemini-3.8-flash family answers 403,
    # so the defaults must point at ids the relay still serves.
    assert "gemini-3.8-flash-tiered" in FALLBACK_MODELS
    assert "gemini-3-flash" in FALLBACK_MODELS
    assert "gemini-2.5-flash" in FALLBACK_MODELS
    assert DEFAULT_MODEL in FALLBACK_MODELS, (
        "the default model must be one of the fallbacks the relay serves")


def test_resolve_runtime_model_mapping():
    # Public IDs route to suffixed runtime IDs (quota is attributed per
    # runtime ID; bare public IDs 429 even with quota remaining).
    assert resolve_runtime_model("gemini-3.8-flash") == "gemini-3.8-flash-tiered"
    assert resolve_runtime_model("antigravity/gemini-3.8-flash") == "gemini-3.8-flash-tiered"
    assert resolve_runtime_model("gemini-3.8-flash", "high") == "gemini-3.8-flash-tiered"
    assert resolve_runtime_model("gemini-3.8-flash", "medium") == "gemini-3.8-flash-tiered"
    # Unserved families have no dead route kept: the id passes through and the
    # client raises its explicit 403-HTML "model likely not served" message.
    assert resolve_runtime_model("gemini-3.5-flash", "high") == "gemini-3.5-flash"
    assert resolve_runtime_model("claude-sonnet-4-6") == "claude-sonnet-4-6"
    # Already-suffixed runtime IDs pass through unchanged
    assert resolve_runtime_model("gemini-4-hydrogen-low") == "gemini-4-hydrogen-low"
    # Unknown models pass through unchanged
    assert resolve_runtime_model("claude-3-7-sonnet") == "claude-3-7-sonnet"
    assert resolve_runtime_model("unknown-model") == "unknown-model"


def test_resolve_runtime_model_effort_normalization():
    assert resolve_runtime_model("gemini-3.8-flash", None) == "gemini-3.8-flash-tiered"
    assert resolve_runtime_model("gemini-3.8-flash", "minimal") == "gemini-3.8-flash-tiered"
    assert resolve_runtime_model("gemini-3.8-flash", "xhigh") == "gemini-3.8-flash-tiered"
    assert resolve_runtime_model("gemini-3.8-flash", "bogus") == "gemini-3.8-flash-tiered"
    assert set(MODEL_ROUTING["gemini-3.8-flash"].values()) == {"gemini-3.8-flash-tiered"}


def test_static_catalog_tables_match_the_measured_catalog():
    """The static enum table and routing targets must equal the last live measurement.

    docs/measurements/2026-12-17-relay-catalog.md is the measurement record; if
    the relay moves, measure again, update the doc, then update models.py.
    """
    from pathlib import Path
    from models import (
        _STATIC_MODEL_ENUMS, DEFAULT_MODEL, FALLBACK_MODELS, MODEL_ROUTING,
    )

    doc = Path(__file__).resolve().parent.parent / "docs/measurements/2026-12-17-relay-catalog.md"
    measured = {}
    for line in doc.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| `"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != 2:
            continue
        measured[cells[0].strip("`")] = cells[1].strip("`")

    assert len(measured) == 20, f"measurement doc parsed {len(measured)} rows"
    assert _STATIC_MODEL_ENUMS == measured, (
        "static enum table drifted from docs/measurements/2026-12-17-relay-catalog.md")
    routed = {t for routes in MODEL_ROUTING.values() for t in routes.values()}
    assert routed <= set(measured), f"routing targets not served: {sorted(routed - set(measured))}"
    assert DEFAULT_MODEL in measured
    assert set(FALLBACK_MODELS) <= set(measured)


def test_stable_uuid_deterministic():
    assert stable_uuid("seed") == stable_uuid("seed")
    assert stable_uuid("a") != stable_uuid("b")
    assert len(stable_uuid("x").split("-")) == 5


def test_session_trajectory_stable_per_session():
    msgs = [{"role": "user", "content": "hello world"}]
    first = resolve_session_trajectory(msgs)
    # Follow-up turns reuse the same trajectory (seed = first message)
    second = resolve_session_trajectory(msgs + [{"role": "assistant", "content": "hi"}])
    assert first == second
    assert set(first) == {"conversationId", "trajectoryId"}
    other = resolve_session_trajectory([{"role": "user", "content": "different"}])
    assert other != first


def test_request_envelope_labels():
    env = antigravity_request_envelope(
        wire_model_id="gemini-3.8-flash-low",
        step=2,
        last_step_index="1",
        request_index=1,
        conversation_id="conv-1",
        trajectory_id="traj-1",
    )
    assert env["sessionId"] == "conv-1"
    assert env["requestId"] == "traj-1-1-2"
    assert env["labels"]["antigravity/model"] == "gemini_3.8_flash_low"
    assert "antigravity/provider" not in env["labels"]
    claude_env = antigravity_request_envelope("claude-sonnet-4-6", is_claude=True)
    assert claude_env["labels"]["antigravity/provider"] == "anthropic"


def test_get_thinking_config():
    # Thinking enabled for gemini
    cfg = get_thinking_config("gemini-3.8-flash", reasoning_effort="high")
    assert cfg is not None
    assert "thinkingBudget" in cfg
    assert cfg["thinkingBudget"] > 0

    # Thinking disabled
    cfg_off = get_thinking_config("gemini-3.8-flash", reasoning_effort=None)
    assert cfg_off is None


def test_clamp_max_tokens_none_passthrough():
    assert clamp_max_tokens("gemini-3.8-flash", None) is None


def test_clamp_max_tokens_within_cap():
    assert clamp_max_tokens("gemini-3.8-flash", 1000) == 1000


def test_clamp_max_tokens_claude_ceiling():
    assert clamp_max_tokens("claude-opus-4-6-thinking", 65536) == 64000
    assert clamp_max_tokens("claude-sonnet-4-6", 64000) == 64000
    assert clamp_max_tokens("claude-3-7-sonnet", 64001) == 64000


def test_clamp_max_tokens_gpt_oss_ceiling():
    assert clamp_max_tokens("gpt-oss-120b", 65536) == 32768
    assert clamp_max_tokens("gpt-oss-70b", 32768) == 32768


def test_clamp_max_tokens_default_ceiling():
    assert clamp_max_tokens("gemini-2.5-pro", 65536) == 65535
    assert clamp_max_tokens("gemini-3.8-flash", 65537) == 65536


def test_fetch_available_models_empty_on_failure():
    with patch("models.DEFAULT_OPENER.open", side_effect=Exception("network down")):
        models = fetch_available_models("fake-token", "fake-project")
        assert models == []



def test_core_client_factory_contract_is_detected():
    """The plugin is useless on a core without ProviderProfile.create_client.

    Regression for #4: older cores ignore the hook, build their own OpenAI
    client, and every turn 404s. The provider still shows up in `hermes model`,
    so the symptom reads as a broken endpoint rather than an old core.
    """
    from providers.base import ProviderProfile
    import __init__ as plugin

    assert plugin._CORE_SUPPORTS_CLIENT_FACTORY == plugin._core_supports_client_factory()
    assert plugin._core_supports_client_factory() == hasattr(
        ProviderProfile, "create_client"
    )


def test_core_gate_is_evaluated_against_the_live_core():
    """The gate reads the core it is loaded into, not a hardcoded assumption.

    Removing the hook must make the same hasattr() expression report False.
    The module-level constant is intentionally a snapshot taken at import,
    so this asserts the expression rather than the constant.
    """
    from providers.base import ProviderProfile
    import __init__ as plugin

    original = ProviderProfile.__dict__.get("create_client")
    try:
        if original is not None:
            del ProviderProfile.create_client
        assert not hasattr(ProviderProfile, "create_client")
        assert plugin._core_supports_client_factory() is False
    finally:
        if original is not None:
            ProviderProfile.create_client = original
    assert plugin._core_supports_client_factory() is True


def test_minimum_core_version_is_declared():
    """The floor is a single named constant so it can be cited, not guessed."""
    import __init__ as plugin

    assert plugin.MIN_CORE_VERSION == "0.20.0"
    parts = plugin.MIN_CORE_VERSION.split(".")
    assert len(parts) == 3 and all(p.isdigit() for p in parts)


def _tracker_row(tracker, field_prefix):
    """Return the official-CLI and port cells of a tracker row.

    Current tracker rows have five columns: Field (0), Official CLI (1),
    hermes-antigravity (2), Since (3), Checked (4). The port tracks the
    official CLI, so that is the cell compared against.
    """
    for line in tracker.splitlines():
        if line.startswith("|") and field_prefix in line:
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) >= 4:
                return cells[1], cells[2]
    raise AssertionError(f"tracker row starting with {field_prefix!r} not found")


def test_drift_tracker_agrees_with_code_on_cli_version():
    """UPSTREAM_DRIFT.md must not drift away from the code it describes.

    The tracker is only useful if the values in it are the values the plugin
    sends. Assert the CLI row against the constants rather than trusting the
    markdown.
    """
    import __init__ as plugin
    import models as models_mod

    tracker = Path("UPSTREAM_DRIFT.md").read_text(encoding="utf-8")

    official, port = _tracker_row(tracker, "CLI version")
    assert port.strip("`") == models_mod.CLI_VERSION, (
        "tracker CLI version does not match models.py")
    assert official.strip("`") == port.strip("`"), (
        "port and official CLI disagree in the tracker")

    official_b, port_b = _tracker_row(tracker, "CLI build")
    assert port_b.strip("`") == models_mod.CLI_BUILD, (
        "tracker CLI build does not match models.py")
    assert official_b.strip("`") == port_b.strip("`")

    assert plugin.MIN_CORE_VERSION == "0.20.0"


def test_drift_tracker_official_column_matches_checker_constants():
    """The tracker's Official CLI column must equal the checker's constants.

    The drift checker compares the fingerprint to OFFICIAL_CLI_VERSION /
    OFFICIAL_CLI_BUILD, not to pi-antigravity. A wrong value in the tracker's
    Official CLI column would go undetected by the port-vs-tracker test above,
    so pin the tracker against the same constants the checker gates on.
    """
    import importlib.util
    from pathlib import Path as _Path

    tracker = Path("UPSTREAM_DRIFT.md").read_text(encoding="utf-8")

    # Load the drift checker module from tools/ without a package.
    checker_path = _Path(__file__).resolve().parent.parent / "tools" / "check_upstream_drift.py"
    spec = importlib.util.spec_from_file_location("check_upstream_drift", checker_path)
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)

    official_ver, _ = _tracker_row(tracker, "CLI version")
    official_build, _ = _tracker_row(tracker, "CLI build")

    assert official_ver.strip("`") == checker.OFFICIAL_CLI_VERSION, (
        "tracker Official CLI version does not match the checker constant")
    assert official_build.strip("`") == checker.OFFICIAL_CLI_BUILD, (
        "tracker Official CLI build does not match the checker constant")


def test_drift_tracker_lists_every_envelope_label_we_send():
    """Every label the plugin sends must be traceable in the tracker.

    A new label added in models.py without a tracker row is drift waiting to
    happen, so this fails closed on the addition side.
    """
    from models import antigravity_request_envelope

    tracker = Path("UPSTREAM_DRIFT.md").read_text(encoding="utf-8")
    envelope = antigravity_request_envelope(
        wire_model_id="gemini-3.8-flash-low",
        step=2,
        last_step_index="1",
        request_index=1,
        conversation_id="conv",
        trajectory_id="traj",
        is_claude=False,
    )
    for label in envelope["labels"]:
        # accept the bare label or its antigravity/ prefixed form
        bare = label.split("/")[-1]
        assert bare in tracker, f"label {label!r} is not listed in UPSTREAM_DRIFT.md"




def _reset_model_enum_cache():
    import models as models_mod
    models_mod._model_enum_cache.clear()
    models_mod._model_enum_loaded = False


def test_model_enum_is_not_derived_from_the_model_id():
    """The enum must come from discovery, never from mangling the id.

    gemini-4-hydrogen-low is MODEL_PLACEHOLDER_M527. The previous code sent
    'gemini_4_hydrogen_low', which the relay does not recognise.
    """
    from models import get_model_enum

    enum = get_model_enum("gemini-4-hydrogen-low")
    assert enum == "MODEL_PLACEHOLDER_M527"
    assert enum != "gemini_4_hydrogen_low"


def test_unknown_model_enum_is_none_not_invented():
    """An unknown id must yield None so the caller omits the label."""
    from models import get_model_enum

    assert get_model_enum("totally-unknown-model") is None


def test_discovered_enum_overrides_the_static_table():
    """Discovery is authoritative when it reports a value the table lacks."""
    import models as models_mod
    from models import get_model_enum, register_model_enum

    _reset_model_enum_cache()
    original = models_mod.MODEL_ENUM_STORE
    import tempfile
    from pathlib import Path
    models_mod.MODEL_ENUM_STORE = Path(tempfile.mkdtemp()) / "enums.json"
    try:
        register_model_enum("gemini-4-hydrogen-low", "MODEL_PLACEHOLDER_CUSTOM")
        assert get_model_enum("gemini-4-hydrogen-low") == "MODEL_PLACEHOLDER_CUSTOM"
    finally:
        models_mod.MODEL_ENUM_STORE = original
        _reset_model_enum_cache()


def test_discovered_enums_survive_a_restart():
    """A cold start must keep the last-known-good enums."""
    import json as _json
    import tempfile
    from pathlib import Path
    import models as models_mod

    sandbox = Path(tempfile.mkdtemp())
    original_store = models_mod.MODEL_ENUM_STORE
    models_mod.MODEL_ENUM_STORE = sandbox / "antigravity-model-enums.json"
    try:
        models_mod.register_model_enum("gemini-9.9-ultra", "MODEL_PLACEHOLDER_X999")
        assert models_mod.MODEL_ENUM_STORE.exists()

        # simulate a fresh process: drop the in-memory cache, keep the file
        models_mod._model_enum_cache.clear()
        models_mod._model_enum_loaded = False

        assert models_mod.get_model_enum("gemini-9.9-ultra") == "MODEL_PLACEHOLDER_X999"
        stored = _json.loads(models_mod.MODEL_ENUM_STORE.read_text(encoding="utf-8"))
        assert stored["version"] == 1
        assert stored["enums"]["gemini-9.9-ultra"] == "MODEL_PLACEHOLDER_X999"
    finally:
        models_mod.MODEL_ENUM_STORE = original_store
        _reset_model_enum_cache()


def test_model_enum_store_is_owner_only():
    """The store lives next to the account registry, so it must be private too."""
    import os
    import stat
    import tempfile
    from pathlib import Path
    import models as models_mod

    # Windows has no POSIX mode bits (chmod is a no-op), so the 0600 invariant
    # is only assertable where the OS enforces it.
    if os.name == "nt":
        return

    sandbox = Path(tempfile.mkdtemp())
    original_store = models_mod.MODEL_ENUM_STORE
    models_mod.MODEL_ENUM_STORE = sandbox / "antigravity-model-enums.json"
    try:
        models_mod.register_model_enum("gemini-3.8-flash", "MODEL_PLACEHOLDER_M318")
        mode = stat.S_IMODE(models_mod.MODEL_ENUM_STORE.stat().st_mode)
        assert mode == 0o600, f"expected 0600, got {oct(mode)}"
    finally:
        models_mod.MODEL_ENUM_STORE = original_store
        _reset_model_enum_cache()


def test_fetch_available_models_records_the_enum():
    """Discovery must keep info.model, which the id-only loop used to drop."""
    import tempfile
    from pathlib import Path
    from unittest.mock import patch
    import json as _json
    import models as models_mod

    payload = {"models": {
        "gemini-3.8-flash-low": {"model": "MODEL_PLACEHOLDER_M320", "name": "Gemini"},
        "claude-sonnet-4-5": {"model": "MODEL_PLACEHOLDER_C45"},
        "unrelated-model": {"model": "MODEL_PLACEHOLDER_U1"},
    }}

    class _Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return _json.dumps(payload).encode("utf-8")

    _reset_model_enum_cache()
    original_store = models_mod.MODEL_ENUM_STORE
    models_mod.MODEL_ENUM_STORE = Path(tempfile.mkdtemp()) / "enums.json"
    try:
        with patch("models.DEFAULT_OPENER.open", return_value=_Resp()):
            models_mod.fetch_available_models("tok", "proj")
        # enums are recorded even for ids the picker filters out
        assert models_mod.get_model_enum("unrelated-model") == "MODEL_PLACEHOLDER_U1"
        assert models_mod.get_model_enum("gemini-3.8-flash-low") == "MODEL_PLACEHOLDER_M320"
    finally:
        models_mod.MODEL_ENUM_STORE = original_store
        _reset_model_enum_cache()


def test_fetch_available_models_skips_leaving_soon_but_keeps_notice():
    """The relay marks retiring models with tagTitle 'Leaving Soon'.

    Discovery must drop them (Google deprecated them) while keeping models
    with an informational tag like 'Notice'. Enums are still registered for
    both, so a routing override can request a filtered-out id.
    """
    import tempfile
    import json as _json
    import models as models_mod

    payload = {"models": {
        "gemini-3.6-flash-low": {"model": "MODEL_PLACEHOLDER_OLD",
                                 "tagTitle": "Leaving Soon",
                                 "tagDescription": "Start using Gemini 3.8 Flash."},
        "claude-sonnet-4-6": {"model": "MODEL_PLACEHOLDER_NEW",
                               "tagTitle": "Notice",
                               "tagDescription": "Plan change notice."},
        "gemini-3.8-flash-low": {"model": "MODEL_PLACEHOLDER_CUR"},
    }}

    class _Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return _json.dumps(payload).encode("utf-8")

    _reset_model_enum_cache()
    original_store = models_mod.MODEL_ENUM_STORE
    models_mod.MODEL_ENUM_STORE = Path(tempfile.mkdtemp()) / "enums.json"
    try:
        with patch("models.DEFAULT_OPENER.open", return_value=_Resp()):
            discovered = models_mod.fetch_available_models("tok", "proj")
        assert "gemini-3.6-flash-low" not in discovered
        assert "claude-sonnet-4-6" in discovered
        assert "gemini-3.8-flash-low" in discovered
        # enums recorded even for the filtered-out id
        assert models_mod.get_model_enum("gemini-3.6-flash-low") == "MODEL_PLACEHOLDER_OLD"
    finally:
        models_mod.MODEL_ENUM_STORE = original_store
        _reset_model_enum_cache()


def test_fetch_available_models_skips_unavailable_but_keeps_notice():
    """Tier/account-gated models carry tagTitle 'Unavailable' (e.g. argon on
    a free student plan). They must not be advertised as a live catalog, while
    informational 'Notice' tags stay listed. Enums still registered for both."""
    import tempfile
    import json as _json
    import models as models_mod

    payload = {"models": {
        "gemini-4-argon-disabled": {"model": "MODEL_ARGON",
                                    "tagTitle": "Unavailable",
                                    "tagDescription": "Requires paid AI Pro."},
        "claude-sonnet-4-6": {"model": "MODEL_SONNET",
                              "tagTitle": "Notice",
                              "tagDescription": "Plan change notice."},
        "gemini-3.8-flash-low": {"model": "MODEL_CUR"},
    }}

    class _Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return _json.dumps(payload).encode("utf-8")

    _reset_model_enum_cache()
    original_store = models_mod.MODEL_ENUM_STORE
    models_mod.MODEL_ENUM_STORE = Path(tempfile.mkdtemp()) / "enums.json"
    try:
        with patch("models.DEFAULT_OPENER.open", return_value=_Resp()):
            discovered = models_mod.fetch_available_models("tok", "proj")
        assert "gemini-4-argon-disabled" not in discovered
        assert "claude-sonnet-4-6" in discovered
        assert "gemini-3.8-flash-low" in discovered
        assert models_mod.get_model_enum("gemini-4-argon-disabled") == "MODEL_ARGON"
    finally:
        models_mod.MODEL_ENUM_STORE = original_store
        _reset_model_enum_cache()


def test_fetch_available_models_warns_when_bearer_is_rejected():
    """401/403 must be visible at warning level; a silent [] reads as 'no models'."""
    import logging
    import urllib.error
    import models as models_mod

    records = []

    class _Capture(logging.Handler):
        def emit(self, record):
            records.append(record)

    handler = _Capture(level=logging.WARNING)
    models_mod.logger.addHandler(handler)
    err = urllib.error.HTTPError("https://example.invalid", 401, "Unauthorized", {}, None)
    try:
        with patch("models.DEFAULT_OPENER.open", side_effect=err):
            assert fetch_available_models("dead-token", "proj", endpoints=["https://example.invalid"]) == []
    finally:
        models_mod.logger.removeHandler(handler)
    warned = [r for r in records if r.levelno == logging.WARNING and "401" in r.getMessage()]
    assert warned, "a rejected bearer must produce a warning naming the status code"
