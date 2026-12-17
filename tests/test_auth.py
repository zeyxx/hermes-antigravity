import os
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import patch
from auth import (
    generate_pkce,
    extract_project_id,
    AntigravityAuthManager,
)


@dataclass
class _StubPooledCredential:
    """Hermetic stand-in for core's PooledCredential (no core import).

    CI runs without the core's third-party deps (ruamel); every pool-touching
    path in auth.py is duck-typed, so the stub only carries the fields the
    tests construct and the code reads.
    """

    provider: str = "antigravity"
    id: str = "pool01"
    label: str = "me-oauth-1"
    auth_type: str = "oauth"
    priority: int = 0
    source: str = "manual:antigravity_pkce"
    access_token: str = ""
    refresh_token: Any | None = None
    base_url: Any | None = None
    expires_at: Any | None = None
    expires_at_ms: int | None = None
    extra: dict = field(default_factory=dict)


def test_generate_pkce():
    verifier, challenge = generate_pkce()
    assert len(verifier) >= 43
    assert len(challenge) >= 43
    assert verifier != challenge


def test_extract_project_id():
    assert extract_project_id({"projectId": "proj-123"}) == "proj-123"
    assert extract_project_id({"cloudaicompanionProject": "proj-456"}) == "proj-456"
    assert extract_project_id({"antigravityProjectId": "proj-789"}) == "proj-789"
    assert extract_project_id({"nested": {"id": "p1"}}) is None


def test_auth_manager_get_valid_token_cached():
    manager = AntigravityAuthManager(
        credentials={
            "access_token": "mock-valid-token-789",
            "refresh_token": "mock-refresh-token-456",
            "expires_at": 9999999999.0,
            "project_id": "proj-abc",
        }
    )
    token, proj = manager.get_credentials()
    assert token == "mock-valid-token-789"


def test_callback_uri_is_derived_from_the_listener_port():
    """The registered redirect must match the port the listener actually binds.

    Google has the redirect URI registered as a literal, so the two cannot drift:
    the port is read from _CALLBACK_PORT rather than hardcoded a second time.
    """
    from auth import _CALLBACK_HOST, _CALLBACK_PORT, REDIRECT_URI

    assert REDIRECT_URI == f"http://localhost:{_CALLBACK_PORT}/oauth-callback"
    assert _CALLBACK_PORT == 51121, (
        "the registered redirect URI pins this port; changing it needs a new OAuth client")
    assert _CALLBACK_HOST == "127.0.0.1", "the callback must bind loopback only"


def test_busy_callback_port_is_reported_with_its_reason():
    """A busy port must be named instead of swallowed.

    Two Hermes profiles can each trigger a login, and the second one used to lose
    its callback silently: `except Exception: pass` swallowed EADDRINUSE and the
    user was told the callback "did not work", sending them to the wrong fix. The
    manual paste fallback still works, so it must be reached with the real reason
    shown.
    """
    import io as _io
    import socket
    from contextlib import redirect_stdout

    import auth as auth_mod

    # Occupy the real port so HTTPServer raises the same EADDRINUSE a second
    # concurrent login would.
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if os.name == "nt":
        # On Windows SO_REUSEADDR lets a second socket bind over the first, so
        # it would not force EADDRINUSE and the test would assert nothing.
        # SO_EXCLUSIVEADDRUSE makes this bind exclusive, which is the real
        # concurrent-login situation (and is Windows-only).
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        blocker.bind((auth_mod._CALLBACK_HOST, auth_mod._CALLBACK_PORT))
        blocker.listen(1)
    except OSError:
        blocker.close()
        return  # port unavailable in this environment; nothing to assert

    buffer = _io.StringIO()
    from accounts import AntigravityAccountRegistry
    manager = auth_mod.AntigravityAuthManager(
        registry=AntigravityAccountRegistry(
            registry_path=__import__('pathlib').Path(__import__('tempfile').mkdtemp()) / 'accounts.json'))
    import sys as _sys
    if not _sys.stdin.isatty():
        # Unattended runs must be refused fast (rule 12): no browser flow,
        # no port probe, just the actionable error.
        try:
            manager.login_interactive()
        except RuntimeError as exc:
            assert "interactive terminal" in str(exc), f"unexpected error: {exc!r}"
        else:
            raise AssertionError("login_interactive must refuse non-TTY runs")
        blocker.close()
        return
    try:
        with redirect_stdout(buffer), \
                patch("webbrowser.open"), \
                patch("builtins.input", side_effect=EOFError):
            try:
                manager.login_interactive()
            except Exception:
                pass  # a cancelled manual paste ends the login
    finally:
        blocker.close()

    output = buffer.getvalue()
    assert str(auth_mod._CALLBACK_PORT) in output, (
        f"the taken port must be named in the message; got: {output!r}")
    assert "already in use" in output, (
        f"the message must say the port is in use; got: {output!r}")


def test_is_port_taken_recognizes_posix_and_windows_error_codes():
    """_is_port_taken reads POSIX errno and Windows winerror.

    The callback bind fails as EADDRINUSE on POSIX (macOS 48, Linux 98), but on
    Windows a busy port surfaces as WSAEADDRINUSE (10048) or WSAEACCES (10013,
    port held with SO_EXCLUSIVEADDRUSE) in ``winerror`` — ``errno`` is
    POSIX-mapped there (13/EACCES) and cannot be trusted. Runs on every OS so
    the Windows branch is protected outside Windows too.
    """
    import auth as auth_mod

    def _oserror(errno=None, winerror=None):
        exc = OSError()
        if errno is not None:
            exc.errno = errno
        if winerror is not None:
            exc.winerror = winerror  # type: ignore[attr-defined]  # Windows-only
        return exc

    # POSIX EADDRINUSE.
    assert auth_mod._is_port_taken(_oserror(errno=98)) is True  # Linux
    assert auth_mod._is_port_taken(_oserror(errno=48)) is True  # macOS
    # Windows: busy port and exclusively-held port, via winerror.
    assert auth_mod._is_port_taken(_oserror(winerror=10048)) is True  # WSAEADDRINUSE
    assert auth_mod._is_port_taken(_oserror(winerror=10013)) is True  # WSAEACCES
    # A bare EACCES errno (13) must NOT match — on Windows the signal is
    # winerror, not the POSIX-mapped errno.
    assert auth_mod._is_port_taken(_oserror(errno=13)) is False
    # Unrelated failures.
    assert auth_mod._is_port_taken(_oserror(errno=2)) is False  # ENOENT
    assert auth_mod._is_port_taken(ValueError("nope")) is False


def test_callback_timeout_is_short_without_a_terminal():
    """Catalog rule 12: unattended runs must fail fast, not wait out the callback window."""
    import io
    import sys
    import auth as auth_mod

    assert auth_mod._callback_timeout() == (120.0 if sys.stdin.isatty() else 5.0)
    with patch("sys.stdin", io.StringIO()):
        assert auth_mod._callback_timeout() == 5.0


def test_provider_declares_public_auth_hooks():
    """The profile must carry auth_handler/refresh_credential, not private writes.

    Catalog admission rule 9 refuses a plugin that rebinds Hermes core at
    runtime, and `hermes plugins validate` enforces it statically. Declaring the
    documented hooks on ProviderProfile is the supported seam.
    """
    import __init__ as plugin
    from providers import get_provider_profile

    profile = get_provider_profile("antigravity")
    assert profile is not None
    assert profile.auth_handler is not None, "auth_handler must be declared"
    assert profile.refresh_credential is not None, "refresh_credential must be declared"
    assert getattr(profile, "_oauth_auth_type", None) is None, (
        "_oauth_auth_type is not read by any core release; drop it")
    assert plugin.register_provider is not None


def test_auth_handler_declines_actions_the_core_owns():
    """Only `add` and `status` are ours; logout/refresh/unknown fall through.

    `status` is claimed so it can append live quota (the core prints nothing
    more once we return True), while `logout` stays core-owned and `refresh` is
    driven by the pool's own rotation via refresh_credential.
    """
    from auth import antigravity_auth_handler

    for action in ("logout", "refresh", "unknown"):
        assert antigravity_auth_handler(action, None) is False, (
            f"{action} must fall through to the core path")


def test_oauth_client_requires_user_configured_env():
    """Rule 11: no embedded vendor client; credentials come from Hermes routes."""
    import os
    from unittest.mock import patch

    import auth as auth_mod

    assert not hasattr(auth_mod, "DEFAULT_CLIENT_ID")
    assert not hasattr(auth_mod, "DEFAULT_CLIENT_SECRET")
    with patch.dict(os.environ, {}, clear=True):
        for name in ("ANTIGRAVITY_CLIENT_ID", "ANTIGRAVITY_CLIENT_SECRET"):
            try:
                auth_mod._required_secret(name, "test")
            except RuntimeError as exc:
                assert name in str(exc)
            else:
                raise AssertionError(f"{name} must be required, never defaulted")


def test_refresh_hook_rotates_tokens_without_touching_any_store():
    """refresh_credential only exchanges the token; the core persists the result."""
    import os
    from unittest.mock import patch

    import auth as auth_mod

    class Entry:
        refresh_token = "old-refresh"

    seen = {}

    def fake_exchange(refresh, cid, csec):
        seen["args"] = (refresh, cid, csec)
        return {"access_token": "new-access", "expires_in": 3600}

    env = {"ANTIGRAVITY_CLIENT_ID": "cid", "ANTIGRAVITY_CLIENT_SECRET": "csec"}
    with patch.dict(os.environ, env), \
         patch.object(auth_mod, "_exchange_refresh_token", side_effect=fake_exchange):
        out = auth_mod.antigravity_refresh_credential(Entry())
    assert seen["args"] == ("old-refresh", "cid", "csec")
    assert out["access_token"] == "new-access"
    assert out["refresh_token"] == "old-refresh"
    assert out["expires_at_ms"] > 0


def test_auth_handler_add_writes_one_pooled_row(monkeypatch=None):
    """`hermes auth add antigravity` must fill the pool the status path reads."""
    import sys
    from unittest.mock import patch

    import auth as auth_mod

    calls = {}

    PooledCredential = _StubPooledCredential

    class _Pool:
        def __init__(self):
            self.added = []

        def entries(self):
            return []

        def add_entry(self, entry):
            calls["add_entry"] = entry
            self.added.append(entry)
            return entry

        def move_entry(self, entry_id, index):
            calls["move_entry"] = (entry_id, index)

        def remove_index(self, index):
            calls["remove_index"] = index

        def set_extra(self, entry_id, **extra):
            calls["set_extra"] = (entry_id, extra)

    class _PoolModule:
        @staticmethod
        def load_pool(name):
            calls["provider"] = name
            return _Pool()

    # stub the login: the handler must be exercised without a real browser flow
    fake_login = {
        "access_token": "ya29.test-token",
        "refresh_token": "1//refresh",
        "expires_at": 9e9,
        "project_id": "proj-test",
        "email": "titouan@example.com",
    }
    fake = type(sys)("agent.credential_pool")
    fake.load_pool = _PoolModule.load_pool
    fake.PooledCredential = PooledCredential
    saved = sys.modules.get("agent.credential_pool")
    sys.modules["agent.credential_pool"] = fake
    try:
        with patch.object(auth_mod, "_antigravity_oauth_login", return_value=fake_login):
            handled = auth_mod.antigravity_auth_handler("add", type("A", (), {"label": None})())
    finally:
        if saved is not None:
            sys.modules["agent.credential_pool"] = saved
        else:
            sys.modules.pop("agent.credential_pool", None)

    assert handled is True
    assert calls.get("provider") == "antigravity"
    assert calls["add_entry"].source == "manual:antigravity_pkce"
    assert calls["add_entry"].access_token
    assert calls["add_entry"].expires_at_ms == int(9e9 * 1000), (
        "the pool row must carry an expiry stamp for proactive refresh")
    assert "titouan@example.com" in calls["add_entry"].label, (
        "the pool row must be labelled with the account that signed in")


def test_auth_add_warns_about_google_tos_before_login(monkeypatch=None):
    """``hermes auth add antigravity`` must warn about the ToS before OAuth.

    Google's Antigravity Terms prohibit third-party OAuth access and carry a
    suspension/termination risk; enforcement is active. The warning is a
    non-negotiable part of the add path, shown before the login flow starts.
    """
    import io
    import sys
    from contextlib import redirect_stdout
    from unittest.mock import MagicMock

    import auth as auth_mod

    class StopBeforeOAuth(Exception):
        pass

    fake = type(sys)("agent.credential_pool")
    fake.load_pool = lambda *a, **k: MagicMock()
    fake.PooledCredential = _StubPooledCredential
    output = io.StringIO()
    env = {"ANTIGRAVITY_CLIENT_ID": "test-client-id",
           "ANTIGRAVITY_CLIENT_SECRET": "test-client-secret"}
    with patch.dict(os.environ, env), \
         patch.dict(sys.modules, {"agent.credential_pool": fake}), \
         patch.object(sys.stdin, "isatty", return_value=True), \
         patch.object(auth_mod, "AntigravityAccountRegistry", return_value=MagicMock()), \
         patch.object(auth_mod.AntigravityAuthManager, "_load_from_registry"), \
         patch.object(auth_mod, "generate_pkce", side_effect=StopBeforeOAuth), \
         redirect_stdout(output):
        try:
            auth_mod.antigravity_auth_handler("add", type("A", (), {"label": None})())
        except StopBeforeOAuth:
            pass
        else:
            raise AssertionError("the interactive login path was not reached")

    out = output.getvalue()
    assert "Terms of Service" in out, "the add path must warn about the ToS"
    assert "suspension or termination" in out.lower(), (
        "the warning must state the concrete account risk")
    assert "API key" in out, "the warning must point at the compliant alternative"


def test_standalone_login_warns_before_starting_oauth():
    """The standalone CLI must warn before generating OAuth parameters."""
    import io
    import sys
    from contextlib import redirect_stdout
    from unittest.mock import MagicMock

    import auth as auth_mod

    output = io.StringIO()
    class StopBeforeOAuth(Exception):
        pass

    def stop_before_oauth():
        raise StopBeforeOAuth

    with patch.object(sys, "argv", ["auth.py", "login"]), \
         patch.dict(os.environ, {"ANTIGRAVITY_CLIENT_ID": "test-client-id",
                                 "ANTIGRAVITY_CLIENT_SECRET": "test-client-secret"}), \
         patch.object(sys.stdin, "isatty", return_value=True), \
         patch.object(auth_mod, "AntigravityAccountRegistry", return_value=MagicMock()), \
         patch.object(auth_mod.AntigravityAuthManager, "_load_from_registry"), \
         patch.object(auth_mod, "generate_pkce", side_effect=stop_before_oauth), \
         redirect_stdout(output):
        try:
            auth_mod.cli_main()
        except StopBeforeOAuth:
            pass
        else:
            raise AssertionError("the interactive login path was not reached")

    warning = output.getvalue()
    assert "Terms of Service" in warning, "standalone login must warn before OAuth"
    assert "suspension or termination" in warning.lower()
    assert "API key" in warning


def _fake_pool_module(rows, *, available=True):
    """A stand-in agent.credential_pool module serving fixed rows."""
    import sys as _sys

    class _Pool:
        def entries(self):
            return list(rows)

        def has_available(self, model=None):
            del model
            return available and bool(rows)

        def select(self, model=None):
            del model
            return rows[0] if rows else None

    fake = type(_sys)("agent.credential_pool")
    fake.load_pool = lambda *a, **k: _Pool()
    return fake


def _pool_row(token, project="proj-pool", label="me-oauth-1"):
    return _StubPooledCredential(
        provider="antigravity",
        id="pool01",
        label=label,
        auth_type="oauth",
        priority=0,
        source="manual:antigravity_pkce",
        access_token=token,
        refresh_token="1//refresh",
        expires_at_ms=int(9e9 * 1000),
        extra={"project_id": project, "email": "me@example.com"},
    )


def test_resolve_pool_credential_prefers_the_leased_token():
    """create_client(api_key=...) must serve the exact row the core leased."""
    import sys

    import auth as auth_mod

    rows = [_pool_row("ya29.leased-token", project="proj-leased")]
    fake = _fake_pool_module(rows)
    saved = sys.modules.get("agent.credential_pool")
    sys.modules["agent.credential_pool"] = fake
    try:
        leased = auth_mod.resolve_pool_credential(prefer_token="ya29.leased-token")
    finally:
        if saved is not None:
            sys.modules["agent.credential_pool"] = saved
        else:
            sys.modules.pop("agent.credential_pool", None)
    assert leased is not None
    assert leased["access_token"] == "ya29.leased-token"
    assert leased["project_id"] == "proj-leased"


def test_resolve_pool_credential_selects_when_no_preference():
    """Without a leased token the rotation-aware select() picks the row."""
    import sys

    import auth as auth_mod

    rows = [_pool_row("ya29.selected-token", project="proj-selected")]
    fake = _fake_pool_module(rows)
    saved = sys.modules.get("agent.credential_pool")
    sys.modules["agent.credential_pool"] = fake
    try:
        leased = auth_mod.resolve_pool_credential()
    finally:
        if saved is not None:
            sys.modules["agent.credential_pool"] = saved
        else:
            sys.modules.pop("agent.credential_pool", None)
    assert leased is not None
    assert leased["access_token"] == "ya29.selected-token"
    assert leased["project_id"] == "proj-selected"


def test_resolve_pool_credential_empty_pool_means_registry_fallback():
    """No usable row -> None so callers fall back to the account registry."""
    import sys

    import auth as auth_mod

    fake = _fake_pool_module([], available=False)
    saved = sys.modules.get("agent.credential_pool")
    sys.modules["agent.credential_pool"] = fake
    try:
        assert auth_mod.resolve_pool_credential() is None
    finally:
        if saved is not None:
            sys.modules["agent.credential_pool"] = saved
        else:
            sys.modules.pop("agent.credential_pool", None)


def test_create_client_serves_the_pool_row_first():
    """Inference must use the pooled row auth_handler wrote (catalog review)."""
    import sys

    from providers import get_provider_profile

    rows = [_pool_row("ya29.inference-token", project="proj-inference")]
    fake = _fake_pool_module(rows)
    saved = sys.modules.get("agent.credential_pool")
    sys.modules["agent.credential_pool"] = fake
    try:
        profile = get_provider_profile("antigravity")
        assert profile is not None
        client = profile.create_client(api_key="ya29.inference-token")
        assert client is not None
    finally:
        if saved is not None:
            sys.modules["agent.credential_pool"] = saved
        else:
            sys.modules.pop("agent.credential_pool", None)
    assert client.auth.credentials["access_token"] == "ya29.inference-token"
    assert client.auth.credentials["project_id"] == "proj-inference"


class _ReclaimPool:
    """Pool stand-in exposing the rows, select(), and reclaim() the resolver uses."""

    def __init__(self, rows, refreshed=None):
        self._rows = list(rows)
        self._refreshed = refreshed
        self.reclaimed = []

    def entries(self):
        return list(self._rows)

    def has_available(self, model=None):
        del model
        return bool(self._rows)

    def select(self, model=None):
        del model
        return self._rows[0] if self._rows else None

    def reclaim(self, credential_id):
        self.reclaimed.append(credential_id)
        return self._refreshed


def _resolve_with_pool(pool, prefer_token):
    import sys

    import auth as auth_mod

    fake = type(sys)("agent.credential_pool")
    fake.load_pool = lambda *a, **k: pool
    saved = sys.modules.get("agent.credential_pool")
    sys.modules["agent.credential_pool"] = fake
    try:
        return auth_mod.resolve_pool_credential(prefer_token=prefer_token)
    finally:
        if saved is not None:
            sys.modules["agent.credential_pool"] = saved
        else:
            sys.modules.pop("agent.credential_pool", None)


def test_resolve_pool_credential_refreshes_expired_leased_row():
    """A leased bearer past its expiry must be refreshed, not served as-is (401 otherwise)."""
    stale = _pool_row("ya29.stale", project="proj-x")
    stale.expires_at_ms = 1000  # long expired
    fresh = _pool_row("ya29.fresh", project="proj-x")
    pool = _ReclaimPool([stale], refreshed=fresh)

    leased = _resolve_with_pool(pool, prefer_token="ya29.stale")

    assert pool.reclaimed == ["pool01"]
    assert leased is not None
    assert leased["access_token"] == "ya29.fresh"


def test_resolve_pool_credential_keeps_a_live_leased_row_without_refresh():
    """A bearer that is still valid is served unchanged; no refresh round trip."""
    live = _pool_row("ya29.live", project="proj-x")
    pool = _ReclaimPool([live], refreshed=None)

    leased = _resolve_with_pool(pool, prefer_token="ya29.live")

    assert pool.reclaimed == []
    assert leased["access_token"] == "ya29.live"


def test_resolve_pool_credential_skips_client_id_config_row():
    """A leased CLIENT_ID is config, never a bearer: serve the OAuth row."""
    import sys

    import auth as auth_mod

    rows = [
        _pool_row("ya29.oauth-token", project="proj-oauth"),
        _pool_row(
            "12345.apps.googleusercontent.com",
            project="proj-oauth",
            label="ANTIGRAVITY_CLIENT_ID",
        ),
    ]
    fake = _fake_pool_module(rows)
    saved = sys.modules.get("agent.credential_pool")
    sys.modules["agent.credential_pool"] = fake
    try:
        leased = auth_mod.resolve_pool_credential(
            prefer_token="12345.apps.googleusercontent.com")
    finally:
        if saved is not None:
            sys.modules["agent.credential_pool"] = saved
        else:
            sys.modules.pop("agent.credential_pool", None)
    assert leased is not None
    assert leased["access_token"] == "ya29.oauth-token"


def test_pool_row_credential_refuses_config_labels():
    """Config rows must normalize to None so callers fall back, never 401."""
    import auth as auth_mod

    for label in ("ANTIGRAVITY_CLIENT_ID", "ANTIGRAVITY_CLIENT_SECRET"):
        row = _pool_row("whatever-stored", label=label)
        assert auth_mod._pool_row_credential(row) is None


def test_resolve_pool_credential_returns_none_when_only_config_rows():
    """Only config rows means no bearer: None so callers use the registry."""
    import sys

    import auth as auth_mod

    rows = [_pool_row("12345.apps.googleusercontent.com",
                      label="ANTIGRAVITY_CLIENT_ID")]
    fake = _fake_pool_module(rows)
    saved = sys.modules.get("agent.credential_pool")
    sys.modules["agent.credential_pool"] = fake
    try:
        assert auth_mod.resolve_pool_credential() is None
    finally:
        if saved is not None:
            sys.modules["agent.credential_pool"] = saved
        else:
            sys.modules.pop("agent.credential_pool", None)


class _NoTtyStdin:
    """Minimal stdin stand-in whose isatty() is False (CI, cron, pipes)."""

    def isatty(self) -> bool:
        return False

    def readline(self) -> str:  # pragma: no cover - input() raises first
        return ""


def _headless_manager():
    import pathlib
    import tempfile

    import auth as auth_mod
    from accounts import AntigravityAccountRegistry

    return auth_mod.AntigravityAuthManager(
        registry=AntigravityAccountRegistry(
            registry_path=pathlib.Path(tempfile.mkdtemp()) / "accounts.json"))


def test_qr_png_is_written_with_the_vendored_generator():
    """The QR PNG must decode as a real PNG with no third-party dependency."""
    import pathlib
    import tempfile

    import auth as auth_mod

    out = pathlib.Path(tempfile.mkdtemp()) / "qr.png"
    path = auth_mod._render_qr_png(
        "https://accounts.google.com/o/oauth2/v2/auth?test=1", out_path=str(out))

    assert path == str(out), f"expected the requested path, got {path!r}"
    data = out.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "PNG signature missing"
    assert data[12:16] == b"IHDR", "PNG IHDR chunk missing"


def test_terminal_qr_prints_half_block_art():
    """The terminal view must render block art, not fail silently."""
    import io
    from contextlib import redirect_stdout

    import auth as auth_mod

    buf = io.StringIO()
    with redirect_stdout(buf):
        ok = auth_mod._print_terminal_qr("https://example.com")

    assert ok is True
    out = buf.getvalue()
    assert "QR CODE" in out, f"missing QR header; got: {out!r}"
    assert any(ch in out for ch in "█▀▄"), "must contain half/full block characters"


def test_headless_login_skips_the_loopback_listener():
    """Explicit headless mode must not bind 51121 nor open a browser."""
    import io
    import os
    import pathlib
    import tempfile
    from contextlib import redirect_stdout

    import auth as auth_mod

    manager = _headless_manager()
    qr_out = pathlib.Path(tempfile.mkdtemp()) / "qr.png"
    buf = io.StringIO()
    env = {"ANTIGRAVITY_HEADLESS": "1",
           "ANTIGRAVITY_QR_OUT": str(qr_out),
           "ANTIGRAVITY_CLIENT_ID": "test-client-id",
           "ANTIGRAVITY_CLIENT_SECRET": "test-client-secret"}
    with patch.dict(os.environ, env), patch.object(auth_mod.sys, "stdin", _NoTtyStdin()), \
            patch("auth.HTTPServer", side_effect=AssertionError(
                "headless mode must not start the loopback listener")), \
            patch("webbrowser.open", side_effect=AssertionError(
                "headless mode must not open a browser")), \
            patch("builtins.input", side_effect=EOFError), \
            redirect_stdout(buf):
        try:
            manager.login_interactive()
        except RuntimeError as exc:
            assert "cancelled" in str(exc).lower(), f"unexpected error: {exc!r}"
        else:
            raise AssertionError("login must end on EOF instead of hanging")

    out = buf.getvalue()
    assert "Headless / manual mode" in out, f"mode must be announced; got: {out!r}"
    assert "accounts.google.com" in out, f"copyable URL missing; got: {out!r}"
    assert "QR CODE" in out, f"terminal QR missing; got: {out!r}"
    assert qr_out.exists(), "QR PNG was not written to ANTIGRAVITY_QR_OUT"


def test_non_tty_without_opt_in_still_refuses():
    """Rule 12: no TTY and no explicit headless request means fail clean."""
    import io
    import os
    from contextlib import redirect_stdout

    import auth as auth_mod

    manager = _headless_manager()
    buf = io.StringIO()
    env = {k: v for k, v in os.environ.items()
           if k not in ("ANTIGRAVITY_HEADLESS", "ANTIGRAVITY_MANUAL",
                        "ANTIGRAVITY_AUTH_CODE")}
    with patch.dict(os.environ, env, clear=True), \
            patch.object(auth_mod.sys, "stdin", _NoTtyStdin()), \
            patch("auth.HTTPServer", side_effect=AssertionError(
                "a refused login must not probe the port")), \
            redirect_stdout(buf):
        try:
            manager.login_interactive()
        except RuntimeError as exc:
            assert "interactive terminal" in str(exc), f"unexpected error: {exc!r}"
        else:
            raise AssertionError("non-TTY login without opt-in must raise")
