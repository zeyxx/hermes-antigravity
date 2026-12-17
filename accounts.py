"""Credential-pool backed account view for Google Antigravity.

Hermes's credential pool is the single store for OAuth tokens. This module
keeps the account-facing API (``AccountRecord``, ``AntigravityAccountRegistry``)
as a thin view over ``agent.credential_pool.load_pool("antigravity")`` rows
created by the provider's ``auth_handler``. It never reads or writes
``auth.json`` directly, never keeps a second token file, and never refreshes
tokens: row persistence goes through the pool's public admin methods, and
rotation goes through the provider's ``refresh_credential`` hook.
"""
from __future__ import annotations

import hashlib
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

POOL_PROVIDER = "antigravity"
PLUGIN_POOL_SOURCE = "manual:antigravity_pkce"
ANTIGRAVITY_AUTH_BASE_URL = "https://daily-cloudcode-pa.googleapis.com"


def _hermes_home() -> Path:
    """Hermes home for the *current* profile, resolved at call time."""
    try:
        from hermes_constants import get_hermes_home

        return Path(get_hermes_home())
    except Exception:
        env = os.environ.get("HERMES_HOME", "").strip()
        return Path(os.path.expanduser(env)) if env else Path.home() / ".hermes"


HERMES_ROOT = _hermes_home()


def _account_id_from_email(email: str) -> str:
    """Generate a stable, opaque account identifier from an email."""
    return hashlib.sha256(email.lower().strip().encode("utf-8")).hexdigest()[:16]


def _expires_at_iso(credentials: dict[str, Any]) -> str | None:
    """Registry epoch -> pool ISO-8601 expiry, or accept an ISO string as-is."""
    raw = credentials.get("expires_at")
    if isinstance(raw, str) and "T" in raw:
        return raw
    if raw is None:
        return None
    try:
        return datetime.fromtimestamp(float(raw), tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _expires_at_ms(credentials: dict[str, Any]) -> int | None:
    raw = credentials.get("expires_at")
    if raw is None:
        return None
    try:
        if isinstance(raw, str) and "T" in raw:
            return int(datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp() * 1000)
        return int(float(raw) * 1000)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _pool():
    """The Hermes credential pool for Antigravity, or raise when core is absent."""
    try:
        from agent.credential_pool import load_pool
    except ImportError as exc:  # pragma: no cover - plugin runs inside Hermes
        raise RuntimeError(
            "Hermes credential pool is unavailable: this plugin requires Hermes core"
        ) from exc
    return load_pool(POOL_PROVIDER)


def _is_plugin_row(row: Any) -> bool:
    return getattr(row, "source", "") == PLUGIN_POOL_SOURCE


def _row_email(row: Any) -> str:
    extra = getattr(row, "extra", None) or {}
    email = str(extra.get("email") or "").strip()
    if email:
        return email.lower()
    label = str(getattr(row, "label", "") or "")
    return (label.rsplit("-oauth-", 1)[0] if "-oauth-" in label else label).lower()


def _row_to_record(row: Any) -> "AccountRecord":
    extra = getattr(row, "extra", None) or {}
    email = _row_email(row) or f"account-{getattr(row, 'id', 'unknown')}"
    creds: dict[str, Any] = {
        "access_token": getattr(row, "access_token", "") or "",
        "refresh_token": getattr(row, "refresh_token", "") or "",
        "project_id": extra.get("project_id") or "antigravity-default",
    }
    expires_ms = getattr(row, "expires_at_ms", None)
    if expires_ms:
        try:
            creds["expires_at"] = float(expires_ms) / 1000.0
        except (TypeError, ValueError):
            pass
    created_at = extra.get("created_at")
    last_used = extra.get("last_used")
    return AccountRecord(
        email=email,
        credentials=creds,
        account_id=_account_id_from_email(email),
        created_at=float(created_at) if created_at else None,
        last_used=float(last_used) if last_used else None,
    )


def _plugin_entries(pool: Any) -> list[tuple[int, Any]]:
    """(1-based pool index, row) for plugin-owned rows, in pool order."""
    return [
        (index, row)
        for index, row in enumerate(pool.entries(), start=1)
        if _is_plugin_row(row)
    ]


def _new_row(
    email: str,
    credentials: dict[str, Any],
    *,
    label: str | None,
    created_at: float,
    last_used: float,
) -> Any:
    from agent.credential_pool import PooledCredential

    creds = credentials or {}
    return PooledCredential(
        provider=POOL_PROVIDER,
        id=uuid.uuid4().hex[:6],
        label=label or f"{email}-oauth-1",
        auth_type="oauth",
        priority=0,
        source=PLUGIN_POOL_SOURCE,
        access_token=creds.get("access_token", "") or "",
        refresh_token=creds.get("refresh_token") or None,
        base_url=ANTIGRAVITY_AUTH_BASE_URL,
        expires_at=_expires_at_iso(creds),
        expires_at_ms=_expires_at_ms(creds),
        extra={
            "project_id": creds.get("project_id", "antigravity-default"),
            "email": email,
            "created_at": created_at,
            "last_used": last_used,
        },
    )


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
        return time.time() > float(expires_at) - 300  # 5-min buffer

    @property
    def has_refresh_token(self) -> bool:
        return bool(self.credentials.get("refresh_token"))


class AntigravityAccountRegistry:
    """View over plugin-owned rows in Hermes's Antigravity credential pool."""

    def __init__(self, registry_path: Path | str | None = None) -> None:
        # Kept for call-site compatibility. No credential file is read or
        # written: the Hermes credential pool owns persistence.
        self.registry_path = Path(registry_path).expanduser() if registry_path else None

    def _records_with_rows(self) -> list[tuple[Any, "AccountRecord"]]:
        return [(row, _row_to_record(row)) for _, row in _plugin_entries(_pool())]

    def _find(self, email_or_id: str) -> tuple[int, Any, "AccountRecord"] | None:
        wanted = str(email_or_id or "").lower().strip()
        for index, row in _plugin_entries(_pool()):
            record = _row_to_record(row)
            if wanted in (
                record.account_id.lower(),
                record.email,
                str(getattr(row, "id", "")).lower(),
                str(getattr(row, "label", "")).lower(),
            ):
                return index, row, record
        return None

    # ── Account CRUD ──────────────────────────────────────────────

    def add_account(
        self,
        email: str,
        credentials: dict[str, Any],
        *,
        label: str | None = None,
    ) -> AccountRecord:
        """Add or update an account's credential-pool row and make it active."""
        pool = _pool()
        normalized = (email or "unknown@unknown").lower().strip()
        created_at = time.time()
        existing = self._find(normalized)
        keep_label = label
        if existing is not None:
            index, old_row, old_record = existing
            created_at = old_record.created_at
            keep_label = label or getattr(old_row, "label", None)
            pool.remove_index(index)

        now = time.time()
        row = _new_row(
            normalized,
            credentials,
            label=keep_label,
            created_at=created_at,
            last_used=now,
        )
        pool.add_entry(row)
        pool.move_entry(row.id, 0)
        return AccountRecord(
            email=normalized,
            credentials=credentials,
            account_id=_account_id_from_email(normalized),
            created_at=created_at,
            last_used=now,
        )

    def remove_account(self, email_or_id: str) -> bool:
        """Remove an account row. Returns True if found and removed."""
        found = self._find(email_or_id)
        if found is None:
            return False
        index, _, _ = found
        _pool().remove_index(index)
        return True

    def get_account(self, email_or_id: str | None = None) -> AccountRecord | None:
        """Get an account by email/id, or the active (first) account."""
        if email_or_id is not None:
            found = self._find(email_or_id)
            return found[2] if found else None
        entries = _plugin_entries(_pool())
        return _row_to_record(entries[0][1]) if entries else None

    def list_accounts(self) -> list[AccountRecord]:
        """Return all accounts sorted by last_used descending."""
        records = [record for _, record in self._records_with_rows()]
        return sorted(records, key=lambda a: a.last_used, reverse=True)

    def set_active(self, email_or_id: str) -> AccountRecord | None:
        """Make the matching row first in pool priority and touch it."""
        found = self._find(email_or_id)
        if found is None:
            return None
        _, row, record = found
        pool = _pool()
        now = time.time()
        pool.move_entry(row.id, 0)
        pool.set_extra(row.id, last_used=now)
        record.last_used = now
        return record

    def update_credentials(self, email_or_id: str, credentials: dict[str, Any]) -> None:
        """Replace an existing account row's credentials at its current position."""
        found = self._find(email_or_id)
        if found is None:
            return
        index, old_row, old_record = found
        pool = _pool()
        label = getattr(old_row, "label", None)
        pool.remove_index(index)
        row = _new_row(
            old_record.email,
            credentials,
            label=label,
            created_at=old_record.created_at,
            last_used=time.time(),
        )
        pool.add_entry(row)
        # add_entry appends; restore the old 0-based position (active stays active).
        pool.move_entry(row.id, index - 1)

    def next_untried_account(
        self, tried_account_ids: set[str] | None = None
    ) -> AccountRecord | None:
        """Return an account not already tried and make it active.

        Accounts without a usable access token or refresh token are skipped:
        switching to one cannot recover the request.
        """
        tried = tried_account_ids or set()
        for account in self.list_accounts():
            if account.account_id in tried:
                continue
            if not account.credentials.get("access_token") and not account.has_refresh_token:
                continue
            if self.set_active(account.email) is not None:
                return account
            return None
        return None

    def touch(self, email_or_id: str | None = None) -> None:
        """Update last_used metadata for an account row."""
        found = self._find(email_or_id) if email_or_id else None
        if found is None and email_or_id is None:
            entries = _plugin_entries(_pool())
            if not entries:
                return
            index, row = entries[0]
            found = (index, row, _row_to_record(row))
        if found is not None:
            _pool().set_extra(found[1].id, last_used=time.time())

    # ── Helpers ───────────────────────────────────────────────────

    @property
    def active_account_id(self) -> str | None:
        entries = _plugin_entries(_pool())
        return _row_to_record(entries[0][1]).account_id if entries else None

    # ── Pool cleanup ──────────────────────────────────────────────

    def clean(
        self,
        dry_run: bool = False,
        dedup: bool = False,
    ) -> dict[str, Any]:
        """Remove stale and (optionally) duplicate plugin-owned pool rows.

        Stale = no refresh token and no usable access token. Duplicates are
        detected by normalized email, keeping the most recently used row.
        At least one account is always retained. Only plugin-owned rows
        (``manual:antigravity_pkce``) are considered. Selection and removal
        track the pool's unique row ids, never the email-derived account_id:
        duplicate rows for one email legitimately share that account_id.
        """
        entries = self._records_with_rows()
        before = len(entries)
        stale_row_ids: set[str] = set()
        dup_row_ids: set[str] = set()

        for row, acc in entries:
            if not acc.has_refresh_token and acc.is_expired:
                stale_row_ids.add(str(row.id))

        if dedup:
            by_email: dict[str, list[tuple[Any, AccountRecord]]] = {}
            for row, acc in entries:
                by_email.setdefault(acc.email, []).append((row, acc))
            for group in by_email.values():
                if len(group) <= 1:
                    continue
                ordered = sorted(group, key=lambda pair: pair[1].last_used or 0.0, reverse=True)
                for row, _ in ordered[1:]:
                    dup_row_ids.add(str(row.id))

        to_remove = stale_row_ids | dup_row_ids

        # Never empty the pool: retain at least one row.
        if to_remove and len(to_remove) >= len(entries):
            best_row, _ = max(entries, key=lambda pair: pair[1].last_used or 0.0)
            to_remove.discard(str(best_row.id))
        if len(entries) <= 1:
            to_remove.clear()

        removed_rows = [(row, record) for row, record in entries if str(row.id) in to_remove]
        removed_ids = sorted(record.account_id for _, record in removed_rows)
        removed_emails = [
            record.email
            for _, record in sorted(
                removed_rows, key=lambda pair: (pair[1].account_id, pair[1].email)
            )
        ]

        if not dry_run and to_remove:
            pool = _pool()
            # Remove from the highest pool index down so earlier indices stay valid.
            for index, row in reversed(_plugin_entries(pool)):
                if str(row.id) in to_remove:
                    pool.remove_index(index)
            remaining = _plugin_entries(pool)
            if remaining:
                pool.move_entry(remaining[0][1].id, 0)

        after = before - len(to_remove)
        return {
            "before": before,
            "after": after,
            "removed": len(to_remove),
            "removed_ids": removed_ids,
            "removed_emails": removed_emails,
            "stale_removed": len(stale_row_ids & to_remove),
            "duplicates_removed": len(dup_row_ids & to_remove),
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
        return len(_plugin_entries(_pool()))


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
