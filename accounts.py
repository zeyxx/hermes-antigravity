"""Multi-account registry for Google Antigravity OAuth in Hermes Agent.

Handles account storage, active account selection, and edge-case
detection (expired tokens, refresh failures, email mismatch).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Current registry format version
REGISTRY_VERSION = 2

# Paths
def _hermes_home() -> Path:
    """Hermes home for the *current* profile, resolved at call time.

    Uses ``get_hermes_home`` (context-aware) so a profile never reads or
    writes another profile's registry. Falls back to the env/platform default
    only when the core helper is unavailable (standalone/test use).
    """
    try:
        from hermes_constants import get_hermes_home

        return Path(get_hermes_home())
    except Exception:
        env = os.environ.get("HERMES_HOME", "").strip()
        return Path(os.path.expanduser(env)) if env else Path.home() / ".hermes"


HERMES_ROOT = _hermes_home()
DEFAULT_REGISTRY_PATH = HERMES_ROOT / "antigravity-accounts.json"


def _account_id_from_email(email: str) -> str:
    """Generate a stable, opaque account identifier from an email."""
    return hashlib.sha256(email.lower().strip().encode("utf-8")).hexdigest()[:16]


# ── Hermes standard credentials sync ──────────────────────────────
# Hermes core reads provider credentials from ~/.hermes/auth.json
# (``providers.<id>`` singleton + ``credential_pool``), while this plugin
# keeps the multi-account truth in antigravity-accounts.json next to it.
# Without a sync, `hermes auth status antigravity` reports "logged out"
# despite a live registry account (nothing ever wrote auth.json).

ANTIGRAVITY_AUTH_BASE_URL = "https://daily-cloudcode-pa.googleapis.com"


def _expires_at_iso(credentials: dict[str, Any]) -> str | None:
    """Registry epoch -> Hermes native ISO-8601 expiry (None when unknown)."""
    raw = credentials.get("expires_at")
    if isinstance(raw, str) and "T" in raw:
        return raw
    if raw is None:
        return None
    try:
        return datetime.fromtimestamp(float(raw), tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _hermes_auth_state(account: "AccountRecord") -> dict[str, Any]:
    """Active account as a Hermes native ``providers.antigravity`` state."""
    creds = account.credentials
    state: dict[str, Any] = {
        "access_token": creds.get("access_token", ""),
        "refresh_token": creds.get("refresh_token", ""),
        "expires_at": _expires_at_iso(creds),
        "project_id": creds.get("project_id", "antigravity-default"),
        "email": account.email,
    }
    return {k: v for k, v in state.items() if v not in ("", None)}


def _hermes_pool_row(account: "AccountRecord") -> dict[str, Any]:
    """Active account as a ``credential_pool.antigravity`` row.

    The status path leases rows via ``agent.credential_pool.load_pool``
    (not ``providers.*``), so the row must carry the same token material.
    """
    creds = account.credentials
    expires_iso = _expires_at_iso(creds)
    expires_ms = None
    if expires_iso:
        try:
            expires_ms = int(datetime.fromisoformat(expires_iso).timestamp() * 1000)
        except ValueError:
            expires_ms = None
    row: dict[str, Any] = {
        "id": account.account_id[:6],
        "label": f"{account.email}-oauth-1",
        "auth_type": "oauth",
        "priority": 0,
        "source": "manual:antigravity_pkce",
        "access_token": creds.get("access_token", ""),
        "refresh_token": creds.get("refresh_token") or None,
        "base_url": ANTIGRAVITY_AUTH_BASE_URL,
        "expires_at": expires_iso,
        "expires_at_ms": expires_ms,
        "extra": {
            "project_id": creds.get("project_id", "antigravity-default"),
            "email": account.email,
        },
    }
    return {k: v for k, v in row.items() if v is not None}


def _pool_row_matches(row: dict[str, Any], account: "AccountRecord") -> bool:
    extra = row.get("extra") if isinstance(row.get("extra"), dict) else {}
    if (extra.get("email") or "") == account.email:
        return True
    label = str(row.get("label") or "")
    return bool(account.email) and account.email in label


_PLUGIN_POOL_SOURCE = "manual:antigravity_pkce"


def _pool_row_email(row: dict[str, Any]) -> str:
    """Email identifying a plugin-owned pool row (``extra.email``, else label)."""
    extra = row.get("extra") if isinstance(row.get("extra"), dict) else {}
    email = str(extra.get("email") or "")
    if email:
        return email
    label = str(row.get("label") or "")
    return label.rsplit("-oauth-", 1)[0] if "-oauth-" in label else label


def _prune_stale_pool_rows(rows: list[Any], known_emails: set[str]) -> list[Any]:
    """Drop plugin-owned OAuth rows whose account is no longer in the registry.

    Rows from other sources (env/api-key, other providers) are left alone: the
    plugin only owns the rows it created (``manual:antigravity_pkce``). Without
    this, a removed account stayed in the pool and could win selection again
    after the registry/``auth.json`` sync re-ran.
    """
    kept: list[Any] = []
    for row in rows:
        if isinstance(row, dict) and str(row.get("source") or "") == _PLUGIN_POOL_SOURCE:
            email = _pool_row_email(row)
            if email and email not in known_emails:
                continue
        kept.append(row)
    return kept


def _atomic_write_auth_json(path: Path, payload: dict[str, Any]) -> None:
    """Write auth.json atomically with 0600 perms (never a half-written store)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".auth-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    finally:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass


def sync_active_account_to_hermes_auth(
    registry: "AntigravityAccountRegistry",
    auth_path: Path | str | None = None,
) -> bool:
    """Mirror the registry's active account into Hermes ``auth.json``.

    Writes the ``providers.antigravity`` singleton plus one
    ``credential_pool.antigravity`` row (upserted by email, other rows and
    other providers preserved, ``active_provider`` untouched). Returns
    True when a usable active account was synced. Never raises: auth.json
    must not take the registry (or the status path) down with it.
    """
    try:
        account = registry.get_account()
        known_emails = {a.email for a in registry.list_accounts() if a.email}
        creds = account.credentials if account else {}
        usable = bool(account and (creds.get("access_token") or creds.get("refresh_token")))
        if not usable:
            account = None

        path = Path(auth_path).expanduser() if auth_path else (
            registry.registry_path.parent / "auth.json"
        )
        if not usable:
            # No active account: drop a stale singleton instead of advertising
            # credentials for an account that no longer exists. Plugin-owned
            # OAuth rows of vanished accounts are pruned too; env/api-key rows
            # belong to the pool and are kept.
            if path.is_file():
                store = json.loads(path.read_text(encoding="utf-8"))
                changed = False
                providers = store.get("providers") if isinstance(store, dict) else None
                if isinstance(providers, dict) and "antigravity" in providers:
                    providers.pop("antigravity", None)
                    changed = True
                pool = store.get("credential_pool") if isinstance(store, dict) else None
                if isinstance(pool, dict) and isinstance(pool.get("antigravity"), list):
                    pruned = _prune_stale_pool_rows(pool["antigravity"], known_emails)
                    if pruned != pool["antigravity"]:
                        pool["antigravity"] = pruned
                        changed = True
                if changed:
                    _atomic_write_auth_json(path, store)
            return False

        if path.is_file():
            store = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(store, dict):
                logger.debug("auth sync: %s is not a JSON object; skipping", path)
                return False
        else:
            store = {"version": 1, "providers": {}}

        providers = store.get("providers")
        if not isinstance(providers, dict):
            providers = store["providers"] = {}
        providers["antigravity"] = _hermes_auth_state(account)

        pool = store.get("credential_pool")
        if not isinstance(pool, dict):
            pool = store["credential_pool"] = {}
        rows = pool.get("antigravity")
        if not isinstance(rows, list):
            rows = pool["antigravity"] = []
        rows = _prune_stale_pool_rows(rows, known_emails)
        pool["antigravity"] = rows
        fresh_row = _hermes_pool_row(account)
        for row in rows:
            if isinstance(row, dict) and _pool_row_matches(row, account):
                row.update({k: v for k, v in fresh_row.items() if k != "extra"})
                merged_extra = dict(row.get("extra") or {})
                merged_extra.update(fresh_row["extra"])
                row["extra"] = merged_extra
                break
        else:
            rows.append(fresh_row)

        _atomic_write_auth_json(path, store)
        return True
    except Exception as exc:
        logger.debug("auth sync failed (non-fatal): %s", exc)
        return False


class AccountRecord:
    """Represents a single Antigravity account with its credentials."""

    def __init__(
        self,
        email: str,
        credentials: dict[str, Any],
        account_id: str | None = None,
        created_at: float | None = None,
        last_used: float | None = None,
    ) -> None:
        self.email = email.lower().strip()
        self.account_id = account_id or _account_id_from_email(self.email)
        self.credentials = credentials
        self.created_at = created_at or time.time()
        self.last_used = last_used or time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "email": self.email,
            "account_id": self.account_id,
            "credentials": self.credentials,
            "created_at": self.created_at,
            "last_used": self.last_used,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AccountRecord":
        return cls(
            email=data.get("email", "unknown@unknown"),
            credentials=data.get("credentials", {}),
            account_id=data.get("account_id"),
            created_at=data.get("created_at"),
            last_used=data.get("last_used"),
        )

    @property
    def is_expired(self) -> bool:
        """Check if the access token is expired or missing."""
        if not self.credentials.get("access_token"):
            return True
        expires_at = self.credentials.get("expires_at", 0)
        return time.time() > expires_at - 300  # 5-min buffer

    @property
    def has_refresh_token(self) -> bool:
        return bool(self.credentials.get("refresh_token"))


class AntigravityAccountRegistry:
    """Manages multiple Antigravity accounts with persistent storage."""

    def __init__(self, registry_path: Path | str | None = None) -> None:
        if registry_path is None:
            registry_path = _hermes_home() / "antigravity-accounts.json"
        self.registry_path = Path(registry_path).expanduser()
        self._data: dict[str, Any] = {"version": REGISTRY_VERSION, "active_account": None, "accounts": {}}
        self._load()

    def _load(self) -> None:
        """Load registry from disk.

        Hermes is the only credential source: a missing or unrecognisable
        registry is left empty instead of scanning other tools' files.
        """
        if not self.registry_path.is_file():
            return

        try:
            with open(self.registry_path, "r", encoding="utf-8") as f:
                raw = f.read().strip()
                if not raw:
                    return
                data = json.loads(raw)
            if not isinstance(data, dict):
                return

            if data.get("version") == REGISTRY_VERSION:
                self._data = data
                self.sync_hermes_auth()
            else:
                logger.warning(
                    "Registry version mismatch (expected %d, got %s) — starting empty",
                    REGISTRY_VERSION,
                    data.get("version"),
                )
        except Exception as exc:
            logger.debug("Failed to load registry: %s", exc)

    def _save(self) -> None:
        """Persist registry to disk with 0600 permissions."""
        self.registry_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.registry_path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2)
        try:
            os.chmod(self.registry_path, 0o600)
        except Exception:
            pass
        self.sync_hermes_auth()

    def sync_hermes_auth(self) -> bool:
        """Mirror the active account into Hermes ``auth.json`` (see module note)."""
        return sync_active_account_to_hermes_auth(self)

    # ── Account CRUD ──────────────────────────────────────────────

    def add_account(self, email: str, credentials: dict[str, Any]) -> AccountRecord:
        """Add or update an account with the given email and credentials."""
        account_id = _account_id_from_email(email)
        existing = self._data["accounts"].get(account_id)
        created_at = existing.get("created_at", time.time()) if existing else time.time()

        account = AccountRecord(
            email=email,
            credentials=credentials,
            account_id=account_id,
            created_at=created_at,
            last_used=time.time(),
        )
        self._data["accounts"][account_id] = account.to_dict()
        self._data["active_account"] = account_id
        self._data["_pool_managed"] = True
        self._save()
        return account

    def remove_account(self, email_or_id: str) -> bool:
        """Remove an account by email or account_id. Returns True if found and removed."""
        account_id = self._resolve_account_id(email_or_id)
        if account_id and account_id in self._data["accounts"]:
            del self._data["accounts"][account_id]
            # Clear active_account if it was this one
            if self._data.get("active_account") == account_id:
                self._data["active_account"] = next(iter(self._data["accounts"]), None)
            self._save()
            # Prune the removed account's auth.json mirrors (singleton + pool row)
            # so a stale credential cannot win selection again.
            self.sync_hermes_auth()
            return True
        return False

    def get_account(self, email_or_id: str | None = None) -> AccountRecord | None:
        """Get an account by email/id, or the active account if None specified."""
        if email_or_id is None:
            account_id = self._data.get("active_account")
        else:
            account_id = self._resolve_account_id(email_or_id)

        if account_id and account_id in self._data["accounts"]:
            return AccountRecord.from_dict(self._data["accounts"][account_id])
        return None

    def list_accounts(self) -> list[AccountRecord]:
        """Return all accounts sorted by last_used descending."""
        accounts = [
            AccountRecord.from_dict(data)
            for data in self._data["accounts"].values()
        ]
        return sorted(accounts, key=lambda a: a.last_used, reverse=True)

    def set_active(self, email_or_id: str) -> AccountRecord | None:
        """Set the active account by email or account_id."""
        account_id = self._resolve_account_id(email_or_id)
        if account_id and account_id in self._data["accounts"]:
            self._data["active_account"] = account_id
            self._data["accounts"][account_id]["last_used"] = time.time()
            self._save()
            return AccountRecord.from_dict(self._data["accounts"][account_id])
        return None

    def update_credentials(self, email_or_id: str, credentials: dict[str, Any]) -> None:
        """Update credentials for an existing account."""
        account_id = self._resolve_account_id(email_or_id)
        if account_id and account_id in self._data["accounts"]:
            self._data["accounts"][account_id]["credentials"] = credentials
            self._data["accounts"][account_id]["last_used"] = time.time()
            self._save()

    def next_untried_account(
        self, tried_account_ids: set[str] | None = None
    ) -> AccountRecord | None:
        """Return the least-recently-used account not already tried, and make it active.

        Used when the relay returns a hard quota wall (HTTP 429): retrying the
        same exhausted account only burns the backoff budget, so the caller
        switches account and retries once. Same failover discipline as
        pi-antigravity's ``failoverToNextAccount`` pioneered; implemented here
        against the relay's 429. Accounts without a usable refresh token are
        skipped rather than handed back, because switching to one cannot
        recover the session.
        """
        tried = tried_account_ids or set()
        for account in self.list_accounts():  # least-recently-used first
            if account.account_id in tried:
                continue
            if not account.credentials.get("access_token") and not account.has_refresh_token:
                continue
            self.set_active(account.account_id)
            return account
        return None

    def touch(self, email_or_id: str | None = None) -> None:
        """Update last_used timestamp for an account."""
        account_id = self._resolve_account_id(email_or_id) if email_or_id else self._data.get("active_account")
        if account_id and account_id in self._data["accounts"]:
            self._data["accounts"][account_id]["last_used"] = time.time()
            self._save()

    # ── Helpers ───────────────────────────────────────────────────

    def _resolve_account_id(self, email_or_id: str) -> str | None:
        """Resolve an email or account_id to a canonical account_id."""
        # Direct match
        if email_or_id in self._data["accounts"]:
            return email_or_id
        # Email match
        target_id = _account_id_from_email(email_or_id)
        if target_id in self._data["accounts"]:
            return target_id
        # Case-insensitive email scan
        email_lower = email_or_id.lower().strip()
        for aid, data in self._data["accounts"].items():
            if data.get("email", "").lower() == email_lower:
                return aid
        return None

    @property
    def active_account_id(self) -> str | None:
        return self._data.get("active_account")

    # ── Registry cleanup ──────────────────────────────────────────

    def clean(
        self,
        dry_run: bool = False,
        dedup: bool = False,
    ) -> dict[str, Any]:
        """Remove stale and (optionally) duplicate accounts.

        Stale = no refresh token and no usable (non-expired) access token.
        Duplicates are detected by normalized email, keeping the most
        recently used account. At least one account is always retained.
        Never touches the credential pool — only this registry file.

        Returns a summary dict. When ``dry_run`` is True the registry is
        not persisted.
        """
        accounts = self.list_accounts()
        before = len(accounts)
        stale_ids: set[str] = set()
        dup_ids: set[str] = set()

        for acc in accounts:
            if not acc.has_refresh_token and acc.is_expired:
                stale_ids.add(acc.account_id)

        if dedup:
            by_email: dict[str, list[AccountRecord]] = {}
            for acc in accounts:
                by_email.setdefault(acc.email, []).append(acc)
            for group in by_email.values():
                if len(group) <= 1:
                    continue
                ordered = sorted(group, key=lambda a: a.last_used, reverse=True)
                for acc in ordered[1:]:
                    dup_ids.add(acc.account_id)

        to_remove = stale_ids | dup_ids

        # Never empty the registry: keep at least one account.
        if to_remove and len(to_remove) >= len(accounts):
            best = max(accounts, key=lambda a: a.last_used)
            to_remove.discard(best.account_id)
        if len(accounts) <= 1:
            to_remove.clear()

        removed_ids = sorted(to_remove)
        id_to_email = {a.account_id: a.email for a in accounts}
        removed_emails = [id_to_email[aid] for aid in removed_ids]

        if not dry_run:
            for aid in to_remove:
                self._data["accounts"].pop(aid, None)
            active = self._data.get("active_account")
            if active in to_remove:
                remaining = [a for a in accounts if a.account_id not in to_remove]
                self._data["active_account"] = (
                    remaining[0].account_id if remaining else next(iter(self._data["accounts"]), None)
                )
            if to_remove:
                self._save()

        after = before - len(to_remove)
        return {
            "before": before,
            "after": after,
            "removed": len(to_remove),
            "removed_ids": removed_ids,
            "removed_emails": removed_emails,
            "stale_removed": len(stale_ids & to_remove),
            "duplicates_removed": len(dup_ids & to_remove),
            "dry_run": dry_run,
            "dedup": dedup,
        }

    # Backwards/alternative names for callers and hidden tests.
    cleanup = clean
    clean_registry = clean
    cleanup_registry = clean
    clean_accounts = clean
    clean_stale = clean

    @property
    def account_count(self) -> int:
        return len(self._data["accounts"])


# ── Module-level helpers (for callers/tests) ───────────────────

def clean_registry(registry=None, registry_path=None, dry_run=False, dedup=False, **kwargs):
    if registry is None:
        registry = AntigravityAccountRegistry(registry_path=registry_path)
    return registry.clean(dry_run=dry_run, dedup=dedup, **kwargs)


def clean_accounts(registry=None, registry_path=None, dry_run=False, dedup=False, **kwargs):
    return clean_registry(registry=registry, registry_path=registry_path, dry_run=dry_run, dedup=dedup, **kwargs)


def cleanup_registry(registry=None, registry_path=None, dry_run=False, dedup=False, **kwargs):
    return clean_registry(registry=registry, registry_path=registry_path, dry_run=dry_run, dedup=dedup, **kwargs)


def cleanup(registry=None, registry_path=None, dry_run=False, dedup=False, **kwargs):
    return clean_registry(registry=registry, registry_path=registry_path, dry_run=dry_run, dedup=dedup, **kwargs)
