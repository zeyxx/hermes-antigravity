"""Credential-pool persistence invariants for the Antigravity plugin.

Hermes's credential pool is the single store for OAuth tokens. These tests read
the real hermetic ``$HERMES_HOME/auth.json`` the core writes and assert the
plugin never maintains a side file, never writes ``providers.antigravity``,
and never drops unrelated rows.
"""
import json
import os
from pathlib import Path


def _home() -> Path:
    return Path(os.environ["HERMES_HOME"])


def _read() -> dict:
    path = _home() / "auth.json"
    assert path.is_file(), f"auth.json was not written in {_home()}"
    return json.loads(path.read_text(encoding="utf-8"))


def _seed_two(reg):
    reg.add_account(email="alice@example.com", credentials={
        "access_token": "ya29.alice", "refresh_token": "rt-alice",
        "expires_at": 9_000_000_000.0, "project_id": "proj-alice"})
    reg.add_account(email="bob@example.com", credentials={
        "access_token": "ya29.bob", "refresh_token": "rt-bob",
        "expires_at": 9_000_000_000.0, "project_id": "proj-bob"})


def _rows(store: dict) -> list[dict]:
    return (store.get("credential_pool") or {}).get("antigravity") or []


def test_add_account_writes_pool_rows_and_no_side_file():
    from accounts import AntigravityAccountRegistry

    reg = AntigravityAccountRegistry()
    _seed_two(reg)

    store = _read()
    rows = _rows(store)
    assert len(rows) == 2, rows
    assert {r["email"] for r in rows} == {
        "alice@example.com", "bob@example.com"}
    assert all(r["source"] == "manual:antigravity_pkce" for r in rows)
    assert rows[0]["access_token"] == "ya29.bob", "last added account is active/first"
    assert "antigravity" not in (store.get("providers") or {}), (
        "the plugin must not write a providers.antigravity singleton")
    assert not (_home() / "antigravity-accounts.json").exists()
    assert not (_home() / "antigravity-accounts.json").exists()


def test_set_active_reorders_pool_rows_only():
    from accounts import AntigravityAccountRegistry

    reg = AntigravityAccountRegistry()
    _seed_two(reg)
    assert reg.set_active("alice@example.com") is not None

    rows = _rows(_read())
    assert [r["email"] for r in rows] == [
        "alice@example.com", "bob@example.com"]
    assert {a.email for a in reg.list_accounts()} == {
        "alice@example.com", "bob@example.com"}


def test_update_credentials_replaces_pool_row_in_place():
    from accounts import AntigravityAccountRegistry

    reg = AntigravityAccountRegistry()
    _seed_two(reg)
    reg.set_active("alice@example.com")
    reg.update_credentials("bob@example.com", {
        "access_token": "ya29.bob-fresh", "refresh_token": "rt-bob-fresh",
        "expires_at": 9_500_000_000.0, "project_id": "proj-bob"})

    rows = _rows(_read())
    emails = [r["email"] for r in rows]
    assert emails == ["alice@example.com", "bob@example.com"], (
        "updating a non-active account must not change active priority")
    bob = next(r for r in rows if r["email"] == "bob@example.com")
    assert bob["access_token"] == "ya29.bob-fresh"
    assert bob["refresh_token"] == "rt-bob-fresh"
    assert reg.account_count == 2


def test_normal_hermes_auth_json_content_is_preserved():
    from accounts import AntigravityAccountRegistry

    # Give the pool an unrelated set first; the store exists before the plugin runs.
    path = _home() / "auth.json"
    path.write_text(json.dumps({
        "version": 1,
        "providers": {"nous": {"access_token": "nous-tok"}},
        "credential_pool": {"nous": [{"id": "x", "access_token": "nous-tok"}]},
        "active_provider": "nous",
    }), encoding="utf-8")
    reg = AntigravityAccountRegistry()
    _seed_two(reg)

    store = _read()
    assert store["providers"]["nous"]["access_token"] == "nous-tok"
    assert store["active_provider"] == "nous"
    assert "antigravity" not in store["providers"]
    assert len(_rows(store)) == 2


def test_plugin_ignores_legacy_registry_file():
    """A pre-existing antigravity-accounts.json is neither read nor modified."""
    from accounts import AntigravityAccountRegistry

    legacy = _home() / "antigravity-accounts.json"
    payload = {"version": 2, "active_account": "old@example.com", "accounts": {
        "old": {"email": "old@example.com", "credentials": {
            "access_token": "old-tok", "refresh_token": "old-ref"}}}}
    legacy.write_text(json.dumps(payload), encoding="utf-8")
    before = legacy.read_text(encoding="utf-8")

    reg = AntigravityAccountRegistry()
    assert reg.account_count == 0
    assert reg.get_account() is None
    reg.add_account(email="new@example.com", credentials={
        "access_token": "new-tok", "refresh_token": "new-ref",
        "expires_at": 9e9})
    # Only the explicitly-named account landed in the pool; the legacy file is untouched.
    assert [a.email for a in reg.list_accounts()] == ["new@example.com"]
    assert legacy.read_text(encoding="utf-8") == before


def test_remove_account_prunes_only_plugin_rows():
    from accounts import AntigravityAccountRegistry

    reg = AntigravityAccountRegistry()
    _seed_two(reg)
    assert reg.remove_account("bob@example.com")

    rows = _rows(_read())
    assert len(rows) == 1
    assert rows[0]["email"] == "alice@example.com"
    assert rows[0]["access_token"] == "ya29.alice"


def test_remove_last_account_drops_plugin_rows_but_keeps_env_rows():
    from accounts import AntigravityAccountRegistry
    from agent.credential_pool import PooledCredential, load_pool

    reg = AntigravityAccountRegistry()
    reg.add_account(email="solo@example.com", credentials={
        "access_token": "ya29.solo", "refresh_token": "rt-solo",
        "expires_at": 9_000_000_000.0, "project_id": "proj-solo"})

    pool = load_pool("antigravity")
    pool.add_entry(PooledCredential(
        provider="antigravity",
        id="env1",
        label="ANTIGRAVITY_ACCESS_TOKEN",
        auth_type="api_key",
        priority=0,
        source="env:ANTIGRAVITY_ACCESS_TOKEN",
        access_token="env-tok",
        base_url=None,
    ))

    assert reg.remove_account("solo@example.com")
    rows = _rows(_read())
    assert len(rows) == 1, rows
    assert rows[0]["source"] == "env:ANTIGRAVITY_ACCESS_TOKEN"


def test_new_registry_instance_reads_the_same_pool():
    from accounts import AntigravityAccountRegistry

    reg = AntigravityAccountRegistry()
    _seed_two(reg)
    reloaded = AntigravityAccountRegistry()
    assert reloaded.get_account().email == "bob@example.com"
    assert reloaded.account_count == 2


def test_empty_registry_writes_no_antigravity_provider():
    from accounts import AntigravityAccountRegistry

    reg = AntigravityAccountRegistry()
    assert reg.account_count == 0
    path = _home() / "auth.json"
    assert not path.exists() or "antigravity" not in (
        json.loads(path.read_text(encoding="utf-8")).get("providers") or {})
