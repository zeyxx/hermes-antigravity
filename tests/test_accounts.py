"""Tests for multi-account registry functionality."""
import json
import os
import tempfile
import time
from pathlib import Path


from accounts import (
    AccountRecord,
    AntigravityAccountRegistry,
    _account_id_from_email,
)


# ── Helpers ─────────────────────────────────────────────────────


def _mkdtemp_outside_hermes(prefix: str = "hermes-home-test-") -> Path:
    """A temp dir guaranteed NOT under ~/.hermes, portably.

    The registry tests need a root the core will not fold back to ~/.hermes.
    tempfile.mkdtemp() alone is not enough: on some hosts TMPDIR lives under
    ~/.hermes (e.g. the Hermes scratch dir), so the sandbox would resolve back
    to the shared root and the assertion would test nothing. Prefer the OS temp
    dir; fall back to the user's home parent if that is itself under ~/.hermes.
    Windows has no /tmp — tempfile.gettempdir() returns %TEMP% there.
    """
    hermes_root = Path.home() / ".hermes"
    base = Path(tempfile.gettempdir()).resolve()
    if base == hermes_root or hermes_root in base.parents:
        base = Path.home()
    return Path(tempfile.mkdtemp(prefix=prefix, dir=str(base)))


def _make_registry(tmpdir, filename="registry.json"):
    """Create a registry instance."""
    path = os.path.join(tmpdir, filename)
    reg = AntigravityAccountRegistry(registry_path=path)
    return reg, []


# ── Unit tests (no registry needed) ─────────────────────────────

def test_account_id_from_email_deterministic():
    id1 = _account_id_from_email("user@example.com")
    id2 = _account_id_from_email("user@example.com")
    id3 = _account_id_from_email("USER@example.com")
    assert id1 == id2 == id3
    assert len(id1) == 16


def test_account_id_from_email_unique_different_emails():
    id1 = _account_id_from_email("alice@example.com")
    id2 = _account_id_from_email("bob@example.com")
    assert id1 != id2


def test_account_record_to_dict_roundtrip():
    creds = {
        "access_token": "test-access",
        "refresh_token": "test-refresh",
        "expires_at": 9999999999.0,
        "project_id": "test-project",
    }
    record = AccountRecord(
        email="test@example.com",
        credentials=creds,
        created_at=1000.0,
        last_used=2000.0,
    )
    data = record.to_dict()
    restored = AccountRecord.from_dict(data)
    assert restored.email == "test@example.com"
    assert restored.account_id == record.account_id
    assert restored.credentials == creds
    assert restored.created_at == 1000.0
    assert restored.last_used == 2000.0


def test_account_record_is_expired_missing_token():
    record = AccountRecord(email="test@example.com", credentials={})
    assert record.is_expired is True


def test_account_record_is_expired_expired_token():
    record = AccountRecord(
        email="test@example.com",
        credentials={"access_token": "tok", "expires_at": time.time() - 100},
    )
    assert record.is_expired is True


def test_account_record_is_expired_valid_token():
    record = AccountRecord(
        email="test@example.com",
        credentials={"access_token": "tok", "expires_at": time.time() + 3600},
    )
    assert record.is_expired is False


def test_account_record_is_expired_5min_buffer():
    record = AccountRecord(
        email="test@example.com",
        credentials={"access_token": "tok", "expires_at": time.time() + 200},
    )
    assert record.is_expired is True


def test_account_record_has_refresh_token():
    record = AccountRecord(
        email="test@example.com",
        credentials={"refresh_token": "r-tok"},
    )
    assert record.has_refresh_token is True

    record2 = AccountRecord(email="test@example.com", credentials={})
    assert record2.has_refresh_token is False


# ── Registry tests ──────────────────────────────────────────────

class TestAntigravityAccountRegistry:

    def test_new_registry_is_empty(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            assert reg.account_count == 0
            assert reg.active_account_id is None
            assert reg.get_account() is None

    def test_add_account(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            creds = {
                "access_token": "at-123",
                "refresh_token": "rt-456",
                "expires_at": 9999999999.0,
                "project_id": "proj-xyz",
            }
            account = reg.add_account(email="alice@example.com", credentials=creds)
            assert reg.account_count == 1
            assert reg.active_account_id == account.account_id
            assert account.email == "alice@example.com"
            assert account.credentials == creds

    def test_add_account_persists_to_disk(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, patches = _make_registry(tmpdir)
            reg.add_account(email="alice@example.com", credentials={"access_token": "tok"})
            for p in patches:
                p.stop()

            # Reload without patches (no legacy migration)
            reg2 = AntigravityAccountRegistry(registry_path=os.path.join(tmpdir, "registry.json"))
            assert reg2.account_count == 1
            acc = reg2.get_account()
            assert acc is not None
            assert acc.email == "alice@example.com"

    def test_add_multiple_accounts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            reg.add_account(email="alice@example.com", credentials={"access_token": "a"})
            reg.add_account(email="bob@example.com", credentials={"access_token": "b"})
            reg.add_account(email="carol@example.com", credentials={"access_token": "c"})
            assert reg.account_count == 3

    def test_set_active_account(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            reg.add_account(email="alice@example.com", credentials={"access_token": "a"})
            reg.add_account(email="bob@example.com", credentials={"access_token": "b"})

            active = reg.get_account()
            assert active is not None
            assert active.email == "bob@example.com"

            result = reg.set_active("alice@example.com")
            assert result is not None
            assert result.email == "alice@example.com"
            assert reg.active_account_id == result.account_id

    def test_set_active_by_account_id(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            acc = reg.add_account(email="alice@example.com", credentials={"access_token": "a"})
            reg.add_account(email="bob@example.com", credentials={"access_token": "b"})

            result = reg.set_active(acc.account_id)
            assert result is not None
            assert result.email == "alice@example.com"

    def test_set_active_nonexistent_account(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            result = reg.set_active("nonexistent@example.com")
            assert result is None

    def test_remove_account_by_email(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            reg.add_account(email="alice@example.com", credentials={"access_token": "a"})
            reg.add_account(email="bob@example.com", credentials={"access_token": "b"})

            assert reg.remove_account("alice@example.com") is True
            assert reg.account_count == 1

            bob = reg.get_account("bob@example.com")
            assert bob is not None
            assert bob.email == "bob@example.com"

    def test_remove_account_by_id(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            acc = reg.add_account(email="alice@example.com", credentials={"access_token": "a"})
            assert reg.remove_account(acc.account_id) is True
            assert reg.account_count == 0

    def test_remove_active_account_clears_active(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            reg.add_account(email="alice@example.com", credentials={"access_token": "a"})
            reg.add_account(email="bob@example.com", credentials={"access_token": "b"})

            active_id = reg.active_account_id
            assert active_id is not None
            reg.remove_account(active_id)

            assert reg.active_account_id is not None
            assert reg.active_account_id != active_id

    def test_remove_nonexistent_account(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            assert reg.remove_account("nonexistent@example.com") is False

    def test_update_credentials(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            reg.add_account(
                email="alice@example.com",
                credentials={"access_token": "old", "refresh_token": "rt"},
            )

            new_creds = {
                "access_token": "new-token",
                "refresh_token": "rt",
                "expires_at": 9999999999.0,
                "project_id": "proj-new",
            }
            reg.update_credentials("alice@example.com", new_creds)

            acc = reg.get_account("alice@example.com")
            assert acc is not None
            assert acc.credentials["access_token"] == "new-token"
            assert acc.credentials["project_id"] == "proj-new"

    def test_list_accounts_sorted_by_last_used(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            reg.add_account(email="alice@example.com", credentials={"access_token": "a"})
            reg.add_account(email="bob@example.com", credentials={"access_token": "b"})
            reg.add_account(email="carol@example.com", credentials={"access_token": "c"})

            time.sleep(0.01)
            reg.touch("alice@example.com")

            accounts = reg.list_accounts()
            assert len(accounts) == 3
            assert accounts[0].email == "alice@example.com"

    def test_no_legacy_migration_from_local_file(self):
        """No legacy token files are read or migrated into the registry."""
        with tempfile.TemporaryDirectory() as tmpdir:
            legacy_path = os.path.join(tmpdir, "legacy-auth.json")
            legacy_data = {
                "access_token": "legacy-access-token",
                "refresh_token": "legacy-refresh-token",
                "expires_at": 9999999999.0,
                "project_id": "legacy-project",
            }
            with open(legacy_path, "w") as f:
                json.dump(legacy_data, f)

            registry_path = os.path.join(tmpdir, "registry.json")
            reg = AntigravityAccountRegistry(registry_path=registry_path)
            assert reg.account_count == 0
            assert reg.get_account() is None

            reg2 = AntigravityAccountRegistry(registry_path=registry_path)
            assert reg2.account_count == 0

    def test_version_mismatch_triggers_migration(self):
        """Loading a registry with wrong version should trigger migration."""
        with tempfile.TemporaryDirectory() as tmpdir:
            registry_path = os.path.join(tmpdir, "registry.json")
            with open(registry_path, "w") as f:
                json.dump({"version": 1, "active_account": None, "accounts": {}}, f)

            reg = AntigravityAccountRegistry(registry_path=registry_path)

            assert reg.account_count == 0

    def test_concurrent_access_safety(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "registry.json")
            reg1 = AntigravityAccountRegistry(registry_path=path)
            reg1.add_account(email="alice@example.com", credentials={"access_token": "a"})

            reg2 = AntigravityAccountRegistry(registry_path=path)
            reg2.add_account(email="bob@example.com", credentials={"access_token": "b"})

            reg3 = AntigravityAccountRegistry(registry_path=path)
            assert reg3.account_count == 2

    def test_plugin_writes_no_credential_file(self):
        """Credentials live only in the core pool; no side file is created."""
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "registry.json")
            reg, _ = _make_registry(tmpdir)
            reg.add_account(email="alice@example.com", credentials={"access_token": "a"})
            assert not os.path.exists(path)
            assert reg.get_account("alice@example.com") is not None


# ── Edge case tests ─────────────────────────────────────────────

class TestEdgeCases:

    def test_empty_registry_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "registry.json")
            with open(path, "w") as f:
                f.write("")

            reg = AntigravityAccountRegistry(registry_path=path)
            assert reg.account_count == 0

    def test_corrupted_registry_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "registry.json")
            with open(path, "w") as f:
                f.write("{not valid json")

            reg = AntigravityAccountRegistry(registry_path=path)
            assert reg.account_count == 0

    def test_add_account_same_email_updates(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            reg.add_account(email="alice@example.com", credentials={"access_token": "old"})
            reg.add_account(email="alice@example.com", credentials={"access_token": "new"})
            assert reg.account_count == 1
            acc = reg.get_account("alice@example.com")
            assert acc is not None
            assert acc.credentials["access_token"] == "new"

    def test_special_characters_in_email(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            email = "user+tag@sub.example.com"
            reg.add_account(email=email, credentials={"access_token": "tok"})
            acc = reg.get_account(email)
            assert acc is not None
            assert acc.email == email.lower()

    def test_email_case_insensitive_lookup(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            reg.add_account(email="Alice@Example.com", credentials={"access_token": "tok"})
            acc = reg.get_account("ALICE@EXAMPLE.COM")
            assert acc is not None
            assert acc.email == "alice@example.com"

    def test_touch_updates_timestamp(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg, _ = _make_registry(tmpdir)
            acc = reg.add_account(email="alice@example.com", credentials={"access_token": "tok"})
            old_ts = acc.last_used
            time.sleep(0.01)
            reg.touch("alice@example.com")
            acc2 = reg.get_account("alice@example.com")
            assert acc2 is not None
            assert acc2.last_used > old_ts


def _isolated_registry(emails):
    """Build a registry on a sandbox path, isolated from the host's ~/.hermes."""
    import tempfile
    from accounts import AntigravityAccountRegistry

    sandbox = Path(tempfile.mkdtemp())
    reg = AntigravityAccountRegistry(registry_path=sandbox / "accounts.json")
    for i, email in enumerate(emails):
        reg.add_account(
            email=email,
            credentials={"access_token": f"tok-{i}", "refresh_token": f"ref-{i}",
                         "expires_at": 9e9},
        )
    return reg


def test_next_untried_account_switches_and_activates():
    reg = _isolated_registry(["a@x.com", "b@x.com"])
    first = reg.next_untried_account()
    assert first is not None
    assert reg.get_account().account_id == first.account_id


def test_next_untried_account_skips_already_tried():
    reg = _isolated_registry(["a@x.com", "b@x.com", "c@x.com"])
    seen = []
    for _ in range(5):
        nxt = reg.next_untried_account(set(seen))
        if nxt is None:
            break
        seen.append(nxt.account_id)
    assert len(seen) == 3, "every account should be offered exactly once"
    assert len(set(seen)) == 3
    assert reg.next_untried_account(set(seen)) is None


def test_next_untried_account_returns_none_when_exhausted():
    reg = _isolated_registry(["only@x.com"])
    acct = reg.get_account()
    assert reg.next_untried_account({acct.account_id}) is None


def test_next_untried_account_skips_account_without_usable_token():
    import tempfile
    from accounts import AntigravityAccountRegistry

    sandbox = Path(tempfile.mkdtemp())
    reg = AntigravityAccountRegistry(registry_path=sandbox / "accounts.json")
    reg.add_account(email="dead@x.com", credentials={})
    reg.add_account(email="live@x.com",
                    credentials={"access_token": "t", "refresh_token": "r", "expires_at": 9e9})
    nxt = reg.next_untried_account()
    assert nxt is not None
    assert nxt.email == "live@x.com"


def test_clean_dedup_keeps_newest_row_for_duplicate_email():
    """Duplicate rows for one email share account_id; cleanup must remove by row id."""
    from accounts import _new_row, _pool

    pool = _pool()
    email = "duplicate@example.com"
    now = time.time()
    older = _new_row(
        email,
        {"access_token": "old", "refresh_token": "r-old", "expires_at": 9e9},
        label=f"{email}-oauth-1",
        created_at=now - 10,
        last_used=now - 10,
    )
    newer = _new_row(
        email,
        {"access_token": "new", "refresh_token": "r-new", "expires_at": 9e9},
        label=f"{email}-oauth-2",
        created_at=now,
        last_used=now,
    )
    pool.add_entry(older)
    pool.add_entry(newer)
    reg = AntigravityAccountRegistry()
    result = reg.clean(dedup=True)
    assert result["before"] == 2
    assert result["after"] == 1
    assert result["removed"] == 1
    assert result["duplicates_removed"] == 1
    kept = reg.get_account(email)
    assert kept is not None
    assert kept.credentials["access_token"] == "new"


def _add_test_row(pool, email, token, *, refresh=None, expires=9e9, last_used=0.0):
    from accounts import _new_row

    creds = {"access_token": token}
    if refresh is not None:
        creds["refresh_token"] = refresh
    if expires is not None:
        creds["expires_at"] = expires
    row = _new_row(
        email,
        creds,
        label=f"{email}-oauth-1",
        created_at=last_used,
        last_used=last_used,
    )
    pool.add_entry(row)
    return row


def test_clean_stale_row_preserves_healthy_row_with_same_email():
    from accounts import _pool

    pool = _pool()
    now = time.time()
    _add_test_row(pool, "dupe@example.com", "healthy", refresh="r", expires=9e9, last_used=now)
    _add_test_row(pool, "dupe@example.com", "", refresh=None, expires=now - 100, last_used=now + 100)
    reg = AntigravityAccountRegistry()
    result = reg.clean(dedup=False)
    assert result["before"] == 2
    assert result["after"] == 1
    assert result["removed"] == 1
    assert result["stale_removed"] == 1
    assert result["duplicates_removed"] == 0
    kept = reg.get_account("dupe@example.com")
    assert kept is not None
    assert kept.credentials["access_token"] == "healthy"


def test_clean_all_stale_rows_keeps_most_recent():
    from accounts import _pool

    pool = _pool()
    now = time.time()
    for i, ts in enumerate((1000.0, 3000.0, 2000.0)):
        _add_test_row(pool, f"stale{i}@example.com", "", refresh=None, expires=now - 100, last_used=ts)
    reg = AntigravityAccountRegistry()
    result = reg.clean(dedup=False)
    assert result["before"] == 3
    assert result["after"] == 1
    assert result["removed"] == 2
    assert result["stale_removed"] == 2
    kept = reg.get_account()
    assert kept is not None
    assert kept.email == "stale1@example.com"


def test_clean_dedup_mixed_stale_duplicate_and_usable():
    from accounts import _pool

    pool = _pool()
    now = time.time()
    _add_test_row(pool, "alice@example.com", "alice-old", refresh="r", expires=9e9, last_used=now - 20)
    _add_test_row(pool, "alice@example.com", "alice-new", refresh="r", expires=9e9, last_used=now)
    _add_test_row(pool, "bob@example.com", "", refresh=None, expires=now - 100, last_used=now + 100)
    _add_test_row(pool, "carol@example.com", "carol", refresh="r", expires=9e9, last_used=now - 30)
    reg = AntigravityAccountRegistry()
    result = reg.clean(dedup=True)
    assert result["before"] == 4
    assert result["after"] == 2
    assert result["removed"] == 2
    assert result["duplicates_removed"] == 1
    assert result["stale_removed"] == 1
    assert reg.get_account("bob@example.com") is None
    alice = reg.get_account("alice@example.com")
    assert alice is not None
    assert alice.credentials["access_token"] == "alice-new"
    carol = reg.get_account("carol@example.com")
    assert carol is not None
    assert carol.credentials["access_token"] == "carol"


def test_clean_dry_run_reports_without_mutating():
    from accounts import _pool

    pool = _pool()
    now = time.time()
    _add_test_row(pool, "dry@example.com", "old", refresh="r", expires=9e9, last_used=now - 10)
    _add_test_row(pool, "dry@example.com", "new", refresh="r", expires=9e9, last_used=now)
    reg = AntigravityAccountRegistry()
    result = reg.clean(dry_run=True, dedup=True)
    assert result["before"] == 2
    assert result["after"] == 1
    assert result["removed"] == 1
    assert result["duplicates_removed"] == 1
    assert result["dry_run"] is True
    assert reg.account_count == 2
    assert reg.clean(dedup=True)["removed"] == 1
    assert reg.account_count == 1


def test_clean_leaves_non_plugin_rows_untouched():
    from accounts import _pool
    from agent.credential_pool import PooledCredential

    pool = _pool()
    now = time.time()
    external = PooledCredential(
        provider="antigravity",
        id="ext001",
        label="external",
        auth_type="api_key",
        priority=0,
        source="env:OTHER_TOKEN",
        access_token="external-token",
    )
    pool.add_entry(external)
    _add_test_row(pool, "plugin-healthy@example.com", "tok", refresh="r", expires=9e9, last_used=now)
    _add_test_row(pool, "plugin-stale@example.com", "", refresh=None, expires=now - 100, last_used=now + 10)
    reg = AntigravityAccountRegistry()
    result = reg.clean(dedup=False)
    assert result["before"] == 2
    assert result["after"] == 1
    assert result["removed"] == 1
    assert reg.account_count == 1
    assert any(row.id == "ext001" for row in pool.entries())
    kept = reg.get_account()
    assert kept is not None
    assert kept.email == "plugin-healthy@example.com"


def _reload_hermes_modules():
    """Re-import accounts/auth/models under the current HERMES_HOME.

    importlib.reload() cannot be used: Hermes' plugin loader executes plugin code
    through runpy, so a reloaded module has no import spec and reload raises
    "spec not found". Dropping the modules and importing them again does the same
    job without needing one.
    """
    import importlib
    import sys

    # `models` is left in sys.modules on purpose: other test modules hold a direct
    # reference to it, and re-importing it here would leave those references bound
    # to a stale object while their tests mutate the fresh one.
    for name in ("accounts", "auth"):
        sys.modules.pop(name, None)
    accounts = importlib.import_module("accounts")
    auth = importlib.import_module("auth")
    return accounts, auth


def test_registry_paths_follow_hermes_home():
    """The plugin resolves the active Hermes home; the core pool owns auth.json."""
    import os

    sandbox = _mkdtemp_outside_hermes()
    sandbox.mkdir(parents=True, exist_ok=True)
    previous = os.environ.get("HERMES_HOME")
    os.environ["HERMES_HOME"] = str(sandbox)
    try:
        accounts, auth = _reload_hermes_modules()
        assert accounts.HERMES_ROOT == accounts._hermes_home()
        assert accounts.HERMES_ROOT == sandbox
        assert not hasattr(accounts, "DEFAULT_REGISTRY_PATH"), (
            "there must be no plugin-side credential file path")
    finally:
        if previous is None:
            os.environ.pop("HERMES_HOME", None)
        else:
            os.environ["HERMES_HOME"] = previous
        _reload_hermes_modules()


def test_two_hermes_homes_have_separate_registries():
    """Two distinct Hermes homes resolve separately, with no plugin file path.

    The plugin reads the active HERMES_HOME at call time; the core credential
    pool then reads auth.json under that home. No plugin-side store is written.
    """
    import os

    roots = []
    for name in ("alpha", "beta"):
        root = _mkdtemp_outside_hermes(prefix=f"hermes-home-test-{name}-")
        root.mkdir(parents=True, exist_ok=True)
        roots.append(root)

    previous = os.environ.get("HERMES_HOME")
    try:
        resolved = []
        for root in roots:
            os.environ["HERMES_HOME"] = str(root)
            accounts, _ = _reload_hermes_modules()
            resolved.append(accounts._hermes_home())
            assert not hasattr(accounts, "DEFAULT_REGISTRY_PATH")
        assert resolved[0] == roots[0]
        assert resolved[1] == roots[1]
        assert resolved[0] != resolved[1]
    finally:
        if previous is None:
            os.environ.pop("HERMES_HOME", None)
        else:
            os.environ["HERMES_HOME"] = previous
        _reload_hermes_modules()
