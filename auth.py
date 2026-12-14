"""Hybrid Authentication & Project Resolution for Google Antigravity in Hermes Agent.

Adapted from Rahul Arya's pi-antigravity (https://github.com/Rahularya01/pi-antigravity, MIT License)
for the Hermes Agent Python runtime.

Multi-account support: credentials are stored in ~/.hermes/antigravity-accounts.json
with automatic migration from legacy single-account format.

Native Hermes auth integration: the provider profile declares `auth_handler` and
`refresh_credential`, the public seam for `hermes auth
add|status|logout|refresh antigravity`. Nothing is written into the core's private
tables.
Standalone CLI (`auth.py login|list|switch|remove|status`) is kept as a fallback.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import pathlib
import secrets
import sys
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

logger = logging.getLogger(__name__)

# Shown before the OAuth flow starts, at the moment of risk. Google's Antigravity
# Additional Terms state that using third-party software to access the Service
# with Antigravity OAuth is a breach "and may be grounds for suspension or
# termination of your Antigravity and/or Gemini CLI accounts." The user must
# see this before signing in.
_TOS_WARNING = (
    "WARNING: Google's Terms of Service prohibit accessing Antigravity with "
    "third-party software using Antigravity OAuth.\n"
    "         Violations may lead to suspension or termination of your "
    "Antigravity and/or Gemini CLI accounts.\n"
    "         For a ToS-compliant integration, use a Gemini AI Studio / "
    "Enterprise API key instead of Antigravity OAuth.\n"
    "         Continue at your own risk."
)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
# The loopback callback listener. Fixed port and host because REDIRECT_URI is
# registered with Google as exactly this URL — the registered redirect cannot be
# changed at runtime. pi-antigravity uses the same 51121.
_CALLBACK_HOST = "127.0.0.1"
_CALLBACK_PORT = 51121


def _callback_timeout() -> float:
    """Seconds to wait for the loopback OAuth callback.

    Interactive terminals get the full window: the user may still be signing
    in in the browser. Unattended runs (cron, gateway, piped stdin) have no
    browser and nobody to paste the fallback code, so waiting only delays an
    inevitable failure — catalog rule 12 wants a clean, fast failure there.
    """
    try:
        interactive = sys.stdin.isatty()
    except Exception:
        interactive = False
    return 120.0 if interactive else 5.0


def _is_port_taken(exc: BaseException) -> bool:
    """True when a callback bind failed because the port is already held.

    POSIX reports EADDRINUSE (macOS 48, Linux 98) via ``errno``. Windows does
    not: ``errno`` is POSIX-mapped (13/EACCES) and unreliable here, so the raw
    WSA code is read from ``winerror`` — 10048 (WSAEADDRINUSE, busy port) or
    10013 (WSAEACCES, port held with SO_EXCLUSIVEADDRUSE, i.e. a second
    concurrent login). Either way the user's recovery is identical.
    """
    if not isinstance(exc, OSError):
        return False
    return (
        getattr(exc, "errno", None) in (48, 98)
        or getattr(exc, "winerror", None) in (10048, 10013)
    )


def _is_headless_requested() -> bool:
    """True when the caller explicitly asked for the manual/headless flow.

    Explicit only: a non-TTY run with no opt-in must keep failing clean
    (catalog rule 12) instead of silently switching to a flow that waits on
    input nobody can provide.
    """
    if os.environ.get("ANTIGRAVITY_HEADLESS", "").strip() in ("1", "true", "True"):
        return True
    if os.environ.get("ANTIGRAVITY_MANUAL", "").strip() in ("1", "true", "True"):
        return True
    return any(a in ("--headless", "--manual") for a in sys.argv[1:])


def _cli_arg_value(flag: str) -> str | None:
    """Value of ``--flag value`` or ``--flag=value`` on the command line."""
    argv = sys.argv[1:]
    for i, token in enumerate(argv):
        if token == flag and i + 1 < len(argv):
            return argv[i + 1]
        if token.startswith(flag + "="):
            return token.split("=", 1)[1]
    return None


def _qr_output_path() -> str:
    """Destination for the QR PNG: explicit override, else Hermes scratch."""
    explicit = _cli_arg_value("--qr-out") or os.environ.get("ANTIGRAVITY_QR_OUT")
    if explicit:
        return explicit
    cache = pathlib.Path.home() / ".hermes" / "cache" / "scratch"
    cache.mkdir(parents=True, exist_ok=True)
    return str(cache / f"antigravity-oauth-{int(time.time())}.png")


def _render_qr_png(url: str, out_path: str | None = None) -> str | None:
    """Write a QR PNG for ``url`` with the vendored pure-Python generator.

    No third-party dependency and no shelling out: ``_qrgen`` is Project
    Nayuki's qrcodegen (MIT) vendored in this repo. The URL never leaves the
    process, so no shortener or image service sees the OAuth state or PKCE
    challenge. Returns the written path, or None when generation fails — the
    printed URL is always the canonical artefact.
    """
    try:
        import struct
        import zlib

        try:
            from ._qrgen import QrCode
        except ImportError:
            from _qrgen import QrCode

        qr = QrCode.encode_text(url, QrCode.Ecc.LOW)
        size = qr.get_size()
        scale, border = 8, 4
        dim = (size + border * 2) * scale

        raw = bytearray()
        for y in range(dim):
            raw.append(0)  # PNG row filter: none
            my = y // scale - border
            for x in range(dim):
                mx = x // scale - border
                dark = 0 <= mx < size and 0 <= my < size and qr.get_module(mx, my)
                raw.extend(b"\x00\x00\x00" if dark else b"\xff\xff\xff")

        def _chunk(tag: bytes, data: bytes) -> bytes:
            crc = zlib.crc32(tag + data) & 0xFFFFFFFF
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

        png = b"\x89PNG\r\n\x1a\n"
        png += _chunk(b"IHDR", struct.pack(">IIBBBBB", dim, dim, 8, 2, 0, 0, 0))
        png += _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        png += _chunk(b"IEND", b"")

        path = out_path or _qr_output_path()
        pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(path).write_bytes(png)
        return path
    except Exception as exc:  # QR is optional; the URL remains canonical.
        logger.debug("QR PNG generation failed: %r", exc)
        return None


def _print_terminal_qr(url: str) -> bool:
    """Print a scannable half-block QR for SSH/headless consoles.

    Half-blocks halve the height (two modules per text row) and one character
    per module halves the width, so a long OAuth URL stays printable. The PNG
    file is the primary artefact; this is a convenience view. Returns False
    when rendering fails — never raises.
    """
    try:
        try:
            from ._qrgen import QrCode
        except ImportError:
            from _qrgen import QrCode

        qr = QrCode.encode_text(url, QrCode.Ecc.LOW)
        size = qr.get_size()
        border = 4
        if size > 80:
            print("(Terminal QR is dense for a long OAuth URL — "
                  "scan the PNG or copy the link above.)")
        print("\n--- QR CODE (scan with your phone) ---")
        y = -border
        while y < size + border:
            row = ""
            for x in range(-border, size + border):
                top = 0 <= x < size and 0 <= y < size and qr.get_module(x, y)
                bottom = 0 <= x < size and 0 <= y + 1 < size and qr.get_module(x, y + 1)
                if top and bottom:
                    row += "█"
                elif top:
                    row += "▀"
                elif bottom:
                    row += "▄"
                else:
                    row += " "
            print(row)
            y += 2
        print("--- end QR ---\n")
        return True
    except Exception as exc:
        logger.debug("terminal QR rendering failed: %r", exc)
        return False


REDIRECT_URI = f"http://localhost:{_CALLBACK_PORT}/oauth-callback"

DEFAULT_CLIENT_ID = os.environ.get("ANTIGRAVITY_CLIENT_ID") or "1071006060591-tmhssin2h21lcre235vtolojh4g403ep.apps.googleusercontent.com"
DEFAULT_CLIENT_SECRET = os.environ.get("ANTIGRAVITY_CLIENT_SECRET") or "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"

SCOPES = [
    "https://www.googleapis.com/auth/aicode",
    "https://www.googleapis.com/auth/cloud-platform",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    "https://www.googleapis.com/auth/cclog",
    "https://www.googleapis.com/auth/experimentsandconfigs",
]

try:
    from .accounts import AntigravityAccountRegistry, AccountRecord
    from .models import DEFAULT_USER_AGENT, DEFAULT_OPENER
except ImportError:
    from accounts import AntigravityAccountRegistry, AccountRecord
    from models import DEFAULT_USER_AGENT, DEFAULT_OPENER


def generate_pkce() -> tuple[str, str]:
    """Generate PKCE verifier and S256 challenge."""
    verifier = secrets.token_urlsafe(64)[:128]
    digest = hashlib.sha256(verifier.encode("utf-8")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("utf-8").rstrip("=")
    return verifier, challenge


def extract_project_id(data: dict[str, Any]) -> str | None:
    """Extract Project ID from dictionary keys."""
    if not isinstance(data, dict):
        return None
    for key in (
        "projectId",
        "project_id",
        "antigravityProjectId",
        "antigravity_project_id",
        "cloudaicompanionProject",
        "userDefinedCloudaicompanionProject",
        "project",
    ):
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, dict) and "id" in val:
            return str(val["id"]).strip()
    return None






class _OAuthCallbackHandler(BaseHTTPRequestHandler):
    auth_code: str | None = None
    state: str | None = None

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/oauth-callback":
            qs = urllib.parse.parse_qs(parsed.query)
            _OAuthCallbackHandler.auth_code = qs.get("code", [None])[0]
            _OAuthCallbackHandler.state = qs.get("state", [None])[0]

            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<html><body><h1>Antigravity authentication successful!</h1><p>You can close this tab.</p></body></html>"
            )
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        pass


class AntigravityAuthManager:
    """Manages Google Antigravity OAuth tokens with multi-account support.

    When account_id is specified, credentials are read/written from the registry.
    When not specified, falls back to the active account in the registry.
    """

    def __init__(
        self,
        credentials: dict[str, Any] | None = None,
        client_id: str = DEFAULT_CLIENT_ID,
        client_secret: str = DEFAULT_CLIENT_SECRET,
        account_id: str | None = None,
        registry: AntigravityAccountRegistry | None = None,
        auto_migrate: bool = True,
    ) -> None:
        self._default_client_id = client_id
        self._default_client_secret = client_secret
        self._registry = registry or AntigravityAccountRegistry()
        self._account_id = account_id
        self._account_record: AccountRecord | None = None

        # If explicit credentials provided (legacy/test path), use them directly
        if credentials is not None:
            self.credentials = credentials
        else:
            # Load from registry
            self._load_from_registry(auto_migrate=auto_migrate)

    @property
    def client_id(self) -> str:
        # Resolved at call time through Hermes's secret route (profile-aware),
        # falling back to the process env for standalone/single-profile runs.
        try:
            from agent.secret_scope import get_secret_str

            val = get_secret_str("ANTIGRAVITY_CLIENT_ID", "")
            if val:
                return val
        except Exception:
            pass
        env = os.environ.get("ANTIGRAVITY_CLIENT_ID")
        if env:
            return env
        return self._default_client_id

    @property
    def client_secret(self) -> str:
        try:
            from agent.secret_scope import get_secret_str

            val = get_secret_str("ANTIGRAVITY_CLIENT_SECRET", "")
            if val:
                return val
        except Exception:
            pass
        env = os.environ.get("ANTIGRAVITY_CLIENT_SECRET")
        if env:
            return env
        return self._default_client_secret

    def _load_from_registry(self, auto_migrate: bool = True) -> None:
        """Load credentials from the account registry."""
        del auto_migrate
        account = self._registry.get_account(self._account_id)
        if account:
            self._account_record = account
            self.credentials = account.credentials
            self._account_id = account.account_id
        else:
            # Hermes onboarding is the only credential source; never read other tools.
            self.credentials = {}

    @property
    def email(self) -> str | None:
        """Return the email of the current account."""
        if self._account_record:
            return self._account_record.email
        return None

    @property
    def account_id(self) -> str | None:
        """Return the account_id of the current account."""
        return self._account_id

    def _persist_credentials(self) -> None:
        """Persist current credentials back to the registry."""
        if self._account_id and self._account_record:
            self._registry.update_credentials(self._account_id, self.credentials)
        if hasattr(self._registry, "sync_hermes_auth"):
            self._registry.sync_hermes_auth()

    def refresh_access_token(self) -> str:
        """Exchange refresh_token for a new access_token."""
        if not self.credentials or not self.credentials.get("refresh_token"):
            raise ValueError("No refresh_token available for Antigravity provider")

        refresh_token = self.credentials["refresh_token"]
        payload = urllib.parse.urlencode(
            {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            TOKEN_URL,
            data=payload,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with DEFAULT_OPENER.open(req, timeout=10.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        new_access_token = data["access_token"]
        expires_in = data.get("expires_in", 3600)
        self.credentials["access_token"] = new_access_token
        self.credentials["expires_at"] = time.time() + expires_in - 60
        self._persist_credentials()
        return new_access_token

    def login_interactive(
        self, email_hint: str | None = None, headless: bool | None = None
    ) -> dict[str, Any]:
        """Perform interactive OAuth 2.0 PKCE flow.

        Args:
            email_hint: Optional email to pre-fill or label the account.
            headless: Skip the loopback listener and use the copyable-link +
                pasted-code flow. Defaults to ANTIGRAVITY_HEADLESS /
                ANTIGRAVITY_MANUAL / `--headless` / `--manual`.

        Returns:
            The credentials dict for the newly authenticated account.

        Raises:
            RuntimeError: when there is no interactive terminal and headless
                mode was not explicitly requested (cron, gateway, pipes).
                Unattended runs must fail clean instead of blocking on input.
        """
        if headless is None:
            headless = _is_headless_requested()
        if not sys.stdin.isatty() and not headless:
            raise RuntimeError(
                "Antigravity login needs an interactive terminal "
                "(no browser flow started). Run `hermes auth add antigravity` "
                "from a terminal to sign in, or set ANTIGRAVITY_HEADLESS=1 for "
                "the copyable-link + pasted-code flow."
            )
        print(_TOS_WARNING)
        verifier, challenge = generate_pkce()
        state = secrets.token_hex(16)
        params = {
            "client_id": self.client_id,
            "redirect_uri": REDIRECT_URI,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": state,
            "access_type": "offline",
            "prompt": "select_account",
        }
        auth_url = f"{AUTH_URL}?{urllib.parse.urlencode(params)}"

        print("\n=== Antigravity Authentication ===")
        if email_hint:
            print(f"Target account: {email_hint}")
        if headless:
            print("Headless / manual mode: open the link below in any browser,")
            print("then paste the code or the full redirect URL back here.")
            print("(A headless host never receives the localhost callback.)")
        print(f"Open this URL in your browser to sign in:\n\n{auth_url}\n")

        # QR stays local: the vendored pure-Python generator encodes the URL
        # in-process, so no shortener or image service sees the OAuth state or
        # the PKCE challenge.
        qr_path = _render_qr_png(auth_url)
        if qr_path:
            print(f"QR code (PNG): {qr_path}")
        _print_terminal_qr(auth_url)

        auth_code = None
        callback_error = None
        if not headless:
            import webbrowser
            try:
                webbrowser.open(auth_url)
            except Exception:
                pass

            # Try starting local server
            try:
                server = HTTPServer((_CALLBACK_HOST, _CALLBACK_PORT), _OAuthCallbackHandler)
                server.timeout = _callback_timeout()
                server.handle_request()
                if _OAuthCallbackHandler.auth_code:
                    auth_code = _OAuthCallbackHandler.auth_code
                server.server_close()
            except OSError as exc:
                # Most commonly another Hermes profile is mid-login on the same fixed
                # port. Say so, instead of reporting a generic callback failure: the
                # fallback below still works, but only if the user is told why.
                callback_error = exc
            except Exception as exc:  # pragma: no cover - defensive
                callback_error = exc

            if callback_error is not None:
                if _is_port_taken(callback_error):
                    print(
                        f"\nPort {_CALLBACK_PORT} is already in use by another "
                        "process (probably another login session in progress)."
                    )
                    print("Close it, or paste the redirect URL below.")
                else:
                    print(
                        "\nThe automatic callback could not start "
                        f"({callback_error})."
                    )
                    print("Paste the redirect URL below.")

        if not auth_code:
            if not headless and callback_error is None:
                print("\nThe automatic callback did not work.")
            prefilled = (
                os.environ.get("ANTIGRAVITY_AUTH_CODE", "").strip()
                or _cli_arg_value("--code")
                or ""
            )
            if prefilled:
                auth_code = prefilled
            else:
                print("Copy the full redirect URL from the browser and paste it here.")
                print("Or paste the authorization code directly.\n")
                try:
                    auth_code = input("Code or URL: ").strip()
                except (EOFError, KeyboardInterrupt):
                    print("\nCancelled.")
                    raise RuntimeError("OAuth login cancelled by user")
            if "code=" in auth_code:
                parsed = urllib.parse.urlparse(auth_code)
                auth_code = urllib.parse.parse_qs(parsed.query).get("code", [auth_code])[0]

        # Exchange code for tokens
        token_payload = urllib.parse.urlencode(
            {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "code": auth_code,
                "code_verifier": verifier,
                "grant_type": "authorization_code",
                "redirect_uri": REDIRECT_URI,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            TOKEN_URL,
            data=token_payload,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with DEFAULT_OPENER.open(req, timeout=10.0) as resp:
            token_data = json.loads(resp.read().decode("utf-8"))

        # Try to get email from userinfo if not provided
        resolved_email = email_hint
        if not resolved_email:
            resolved_email = self._fetch_user_email(token_data["access_token"])

        creds = {
            "access_token": token_data["access_token"],
            "refresh_token": token_data.get("refresh_token", ""),
            "expires_at": time.time() + token_data.get("expires_in", 3600) - 60,
            "project_id": "antigravity-default",
        }

        # Resolve projectId via loadCodeAssist
        try:
            proj = self.discover_project_id(creds["access_token"])
            if proj:
                creds["project_id"] = proj
        except Exception:
            pass

        self.credentials = creds

        # Persist by the Google account that just signed in. The manager may
        # already have loaded the previous active account; updating that record
        # keeps the old email and makes a second login look like a no-op.
        email = resolved_email or "unknown@unknown"
        matched = self._registry.get_account(email) if email != "unknown@unknown" else None
        if matched:
            self._registry.update_credentials(matched.account_id, creds)
            self._registry.set_active(matched.account_id)
            self._account_record = self._registry.get_account(matched.account_id)
            self._account_id = matched.account_id
        else:
            self._account_record = self._registry.add_account(email=email, credentials=creds)
            self._account_id = self._account_record.account_id

        print("Antigravity authentication saved successfully!")
        if self._account_record:
            print(f"  Account: {self._account_record.email}")
        print(f"  ID     : {self._account_id}")
        print(f"  Project: {creds.get('project_id', 'antigravity-default')}\n")
        return creds

    def _fetch_user_email(self, access_token: str) -> str | None:
        """Fetch the authenticated user's email via Google userinfo API."""
        url = "https://www.googleapis.com/oauth2/v2/userinfo"
        req = urllib.request.Request(
            url,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        try:
            with DEFAULT_OPENER.open(req, timeout=5.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data.get("email")
        except Exception:
            return None

    def discover_project_id(self, token: str) -> str | None:
        """Call /v1internal:loadCodeAssist to discover the user's project ID.

        The relay needs no client-identity metadata (probed 2026-10-14:
        empty metadata answers 200 with the project like ideType-bearing
        calls), so none is sent (catalog rule 11).
        """
        req = urllib.request.Request(
            "https://daily-cloudcode-pa.googleapis.com/v1internal:loadCodeAssist",
            data=json.dumps({}).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": DEFAULT_USER_AGENT,
            },
            method="POST",
        )
        try:
            with DEFAULT_OPENER.open(req, timeout=8.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return extract_project_id(data)
        except Exception as exc:
            logger.debug("loadCodeAssist discovery error: %s", exc)
            return None

    def get_credentials(self) -> tuple[str, str]:
        """Return (access_token, project_id), auto-refreshing if expired.

        If no account exists or all accounts are expired with no refresh token,
        triggers interactive login.
        """
        if not self.credentials or not self.credentials.get("access_token"):
            raise RuntimeError(
                "Antigravity is not authenticated. Run `hermes auth add antigravity` "
                "to sign in; inference never starts an interactive login."
            )

        # Check expiration (< 5 min)
        if time.time() > self.credentials.get("expires_at", 0) - 300:
            refreshed = False
            if self.credentials.get("refresh_token"):
                try:
                    self.refresh_access_token()
                    refreshed = True
                except Exception as exc:
                    logger.warning("Token refresh failed: %s, prompting interactive login", exc)
            if not refreshed:
                raise RuntimeError(
                    "Antigravity token refresh failed and no interactive login is "
                    "allowed on the inference path. Run `hermes auth add antigravity`."
                )

        return self.credentials["access_token"], self.credentials.get(
            "project_id", "antigravity-default"
        )


# ── Hermes Auth Native Integration ─────────────────────────────────

def _antigravity_oauth_login(args) -> dict:
    """Login function for hermes auth add antigravity --type oauth."""
    email_hint = getattr(args, "label", None)
    registry = AntigravityAccountRegistry()
    # Don't auto-migrate legacy tokens — force fresh OAuth
    mgr = AntigravityAuthManager(registry=registry, auto_migrate=False)
    creds = mgr.login_interactive(email_hint=email_hint)
    return {
        "access_token": creds["access_token"],
        "refresh_token": creds.get("refresh_token", ""),
        "expires_at": creds.get("expires_at", time.time() + 3600),
        "project_id": creds.get("project_id", "antigravity-default"),
        "email": mgr.email or "unknown@unknown",
    }


def _antigravity_token_extractor(creds: dict) -> str:
    """Extract the access token from antigravity credentials."""
    return creds["access_token"]


def _antigravity_fields_extractor(creds: dict, provider: str) -> dict:
    """Extract additional fields for the credential pool entry.

    project_id and email go into the 'extra' dict (accepted by PooledCredential),
    while refresh_token and base_url are proper dataclass fields.
    """
    return {
        "refresh_token": creds.get("refresh_token"),
        "base_url": "https://daily-cloudcode-pa.googleapis.com",
        "extra": {
            "project_id": creds.get("project_id"),
            "email": creds.get("email"),
        },
    }


def antigravity_refresh_credential(entry: Any) -> dict[str, Any] | None:
    """``ProviderProfile.refresh_credential``: rotate one pooled row's token pair.

    Called by ``agent.credential_pool`` on its own schedule; returning rotated
    fields is what keeps the bearer out of the "still live" bucket. The refresh
    token itself is re-read from the account registry rather than trusted from
    the pool row, so a stale pool copy cannot pin a dead pair.
    """
    access = (getattr(entry, "access_token", "") or "").strip()
    refresh = (getattr(entry, "refresh_token", "") or "").strip()
    if not refresh:
        return None

    creds = {
        "access_token": access,
        "refresh_token": refresh,
        "expires_at": getattr(entry, "expires_at", None),
        "project_id": (getattr(entry, "extra", {}) or {}).get("project_id")
        or "antigravity-default",
    }
    manager = AntigravityAuthManager(credentials=creds, auto_migrate=False)
    rotated = manager.refresh_access_token()
    refreshed_credentials = manager.credentials or {}
    expires_at = refreshed_credentials.get("expires_at")
    return {
        "access_token": rotated,
        "refresh_token": refreshed_credentials.get("refresh_token", refresh),
        "expires_at_ms": int(float(expires_at) * 1000) if expires_at else None,
    }


# Refresh a row this long before its recorded expiry (matches the core's expiry skew).
_LEASE_EXPIRY_SKEW_MS = 120_000


def _row_expiring(row: Any) -> bool:
    """True when a pooled row's access token is expired or about to expire."""
    expires_ms = getattr(row, "expires_at_ms", None)
    try:
        return bool(expires_ms) and float(expires_ms) <= time.time() * 1000 + _LEASE_EXPIRY_SKEW_MS
    except (TypeError, ValueError):
        return False


# Pool labels that are OAuth client config, never bearers. The core leases
# whatever is stored under env_vars as api_key; serving CLIENT_ID/SECRET as
# the bearer makes every endpoint answer 401 and the picker prompt for a
# CLIENT_ID. Skipped here so select() (or the registry fallback) serves the
# OAuth row instead.
_NON_BEARER_LABELS = frozenset({"ANTIGRAVITY_CLIENT_ID", "ANTIGRAVITY_CLIENT_SECRET"})


def resolve_pool_credential(
    prefer_token: str | None = None,
    model: str | None = None,
) -> dict[str, Any] | None:
    """Lease (access_token, project_id, label) from the core credential pool.

    Pool-first per catalog review: inference and discovery must use the row
    ``auth_handler`` wrote, not the plugin's own account registry file.
    ``pool.select()`` is rotation/cooldown aware (it refreshes pending rows
    itself); ``prefer_token`` matches the bearer the core already leased into
    ``create_client(api_key=...)`` so both sides serve the same row. Returns
    None when the pool is unreachable or holds no usable row — callers fall
    back to the registry (standalone use outside Hermes).
    """
    try:
        from agent.credential_pool import load_pool
    except ImportError:
        return None
    try:
        pool = load_pool("antigravity")
    except Exception:
        return None
    try:
        if prefer_token:
            wanted = prefer_token.strip()
            for row in pool.entries():
                if getattr(row, "label", "") in _NON_BEARER_LABELS:
                    continue
                token = (getattr(row, "access_token", "") or "").strip()
                if token and token == wanted:
                    # The bearer may have expired since the pool last refreshed it. Serving it
                    # unchanged makes every endpoint answer 401, which discovery reports as an
                    # empty model list. reclaim() refreshes an expiring row the way select()
                    # does; if it cannot (cooldown), fall through to the rotation-aware select.
                    if _row_expiring(row) and hasattr(pool, "reclaim"):
                        refreshed = pool.reclaim(getattr(row, "id", ""))
                        if refreshed is not None:
                            return _pool_row_credential(refreshed)
                        break
                    return _pool_row_credential(row)
        if pool.has_available(model=model):
            row = pool.select(model=model)
            if row is not None:
                return _pool_row_credential(row)
    except Exception:
        return None
    return None


def _pool_row_credential(row: Any) -> dict[str, Any] | None:
    """Normalize one pooled row to a static credential dict for the manager."""
    if getattr(row, "label", "") in _NON_BEARER_LABELS:
        return None
    token = (getattr(row, "access_token", "") or "").strip() or (
        getattr(row, "runtime_api_key", "") or ""
    ).strip()
    if not token:
        return None
    extra = getattr(row, "extra", None) or {}
    project = extra.get("project_id") or "aicode-consumers"
    expires_ms = getattr(row, "expires_at_ms", None)
    try:
        expires_at = float(expires_ms) / 1000.0 if expires_ms else time.time() + 3600
    except (TypeError, ValueError):
        expires_at = time.time() + 3600
    return {
        "access_token": token,
        "refresh_token": (getattr(row, "refresh_token", "") or "") or None,
        "project_id": project,
        "expires_at": expires_at,
        "email": extra.get("email"),
        "pool_label": getattr(row, "label", None),
    }


def antigravity_auth_handler(action: str, args: Any) -> bool:
    """``ProviderProfile.auth_handler`` for Google Antigravity.

    The core calls this first for ``hermes auth add|status|logout|refresh
    antigravity``. Return True when the plugin owned the action.

    ``add`` and ``status`` are handled here:

    - ``add`` is ours: the login owns a Google OAuth 2.0 PKCE flow with a
      loopback callback, and the core has no token endpoint to call for it.
    - ``status`` is ours so it can append live quota: the core's pool status
      (logged in, account count, base url) is reproduced, then a quota line is
      read from Antigravity. When we own ``status`` the core prints nothing
      more, so the pool facts must be restated here — losing them would make
      the command quieter, not richer.
    - ``logout`` stays core-owned: it removes from the same pool this handler
      fills, and our ``remove`` step already cleans the account registry.
    - ``refresh`` is owned by the core: declaring ``refresh_credential`` makes
      the pool rotate the token itself, so handling it here would double-refresh.
    """
    if action == "add":
        return _antigravity_auth_add(args)
    if action == "status":
        return _antigravity_auth_status(args)
    return False


def _antigravity_auth_add(args: Any) -> bool:
    from agent.credential_pool import load_pool

    from uuid import uuid4

    from agent.credential_pool import PooledCredential

    pool = load_pool("antigravity")
    creds = _antigravity_oauth_login(args)
    token = _antigravity_token_extractor(creds)
    fields = _antigravity_fields_extractor(creds, "antigravity")
    label = (getattr(args, "label", None) or "").strip() or (
        f"{creds.get('email') or 'antigravity'}-oauth-{len(pool.entries()) + 1}"
    )
    entry = PooledCredential(
        provider="antigravity",
        id=uuid4().hex[:6],
        label=label,
        auth_type="oauth",
        priority=0,
        source="manual:antigravity_pkce",
        access_token=token,
        refresh_token=fields.get("refresh_token"),
        base_url=fields.get("base_url"),
        expires_at_ms=int(float(creds.get("expires_at", time.time() + 3600)) * 1000),
        extra=fields.get("extra") or {},
    )
    pool.add_entry(entry)
    who = creds.get("email") or "unknown"
    print(f"Signed in to Google Antigravity as {who} ({label}).")
    return True


def _antigravity_auth_status(args: Any) -> bool:
    """``hermes auth status antigravity`` — pool status plus live quota.

    Reproduces what the core's ``get_plugin_oauth_auth_status`` path would
    print for a plugin-mirrored provider, then measures and appends the
    account's remaining quota. The quota read is best-effort and read-only: an
    unreachable relay or a free-tier account reports that explicitly and never
    turns a healthy login into a failure.
    """
    from agent.credential_pool import load_pool

    # Loading the registry mirrors the active account into the standard
    # Hermes credentials (auth.json) as a side effect; do it before reading
    # the pool so a registry-only account still appears in this status.
    registry = AntigravityAccountRegistry()

    provider = getattr(args, "provider", "antigravity") or "antigravity"
    entries = [
        e for e in load_pool(provider).entries()
        if (e.access_token or e.agent_key or "").strip()
    ]

    # Mirror the core's expiry notion so 'logged in' agrees with the pool.
    live = [e for e in entries if not _pool_entry_expired(e)]

    if not live:
        print(f"{provider}: logged out")
        print("  Run `hermes auth add antigravity` to sign in.")
        return True

    print(f"{provider}: logged in")
    print(f"  accounts: {len(entries)}")
    base_url = next((e.base_url for e in live if e.base_url), "") or ""
    if base_url:
        print(f"  api_base_url: {base_url}")

    # Show quota for the accounts that actually exist in the Hermes credential
    # pool (the same set `hermes auth list` reports), not for stale registry
    # entries that may have been left behind by older versions.
    pool_entries = [
        e for e in load_pool(provider).entries()
        if (e.access_token or e.agent_key or "").strip()
        and (getattr(e, "label", "") or "") not in _NON_BEARER_LABELS
    ]

    account = registry.get_account()
    if account is not None:
        print(f"  account: {account.email}")

    printed = False
    for entry in pool_entries:
        extra = getattr(entry, "extra", None) or {}
        email = extra.get("email") or getattr(entry, "label", "") or "unknown"
        project_id = extra.get("project_id") or "antigravity-default"
        creds = {
            "access_token": (getattr(entry, "access_token", "") or "").strip(),
            "refresh_token": (getattr(entry, "refresh_token", "") or "").strip() or None,
            "expires_at": (float(getattr(entry, "expires_at_ms", 0) or 0) / 1000.0)
            if getattr(entry, "expires_at_ms", None)
            else None,
            "project_id": project_id,
        }
        mgr = AntigravityAuthManager(credentials=creds, auto_migrate=False)
        try:
            token, project_id = mgr.get_credentials()
        except Exception as exc:
            # get_credentials may have refreshed; if still no token, try entry token
            token = creds["access_token"]
            if not token:
                print(f"  {email}: credentials unavailable ({exc})")
                continue
        try:
            from .models import fetch_account_quota
            from . import quota as _quota_mod
        except ImportError:
            from models import fetch_account_quota
            import quota as _quota_mod
        try:
            snapshot = fetch_account_quota(token, project_id, email=email, timeout=6.0)
        except Exception as exc:
            print(f"  {email}: quota unavailable ({exc})")
            continue
        printed = True
        plan = snapshot.get("plan")
        groups = snapshot.get("groups") or []
        models = snapshot.get("models") or []
        low = [m for m in models if _quota_mod.quota_is_low(m)]
        print(f"  {email}: plan={plan or '?'}")
        if groups:
            for group in groups:
                buckets = ", ".join(
                    f"{b['displayName']} {_quota_mod.percent_label(b.get('remainingFraction'))}"
                    for b in group.get("buckets", [])
                )
                print(f"    {group['displayName']} — {buckets}")
        else:
            print(f"    {len(models)} models advertised, {len(low)} exhausted")

    if not printed and not pool_entries:
        account = registry.get_account()
        if account is not None:
            print(f"  account: {account.email}")
            _print_quota_status(registry, account)

    return True


def _pool_entry_expired(entry: Any) -> bool:
    """A pooled OAuth row is expired when its expiry is in the past."""
    import time as _time

    expires_ms = getattr(entry, "expires_at_ms", None)
    if expires_ms is not None:
        return int(expires_ms) <= int(_time.time() * 1000)

    expires = getattr(entry, "expires_at", None)
    if not expires:
        return False
    try:
        from datetime import datetime

        if isinstance(expires, (int, float)):
            return float(expires) <= _time.time()
        clean = str(expires).strip()
        if clean.endswith("Z"):
            clean = clean[:-1] + "+00:00"
        parsed = datetime.fromisoformat(clean)
        if parsed.tzinfo is None:
            from datetime import timezone
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp() <= _time.time()
    except Exception:
        return False


def _print_all_account_quotas(registry: "AntigravityAccountRegistry") -> None:
    """Print quota for every registered account (best-effort, read-only)."""
    accounts = registry.list_accounts()
    if not accounts:
        return
    for account in accounts:
        mgr = AntigravityAuthManager(account_id=account.account_id, registry=registry)
        try:
            token, project_id = mgr.get_credentials()
        except Exception as exc:
            print(f"  {account.email}: credentials unavailable ({exc})")
            continue
        try:
            from .models import fetch_account_quota
            from . import quota as _quota_mod
        except ImportError:
            from models import fetch_account_quota
            import quota as _quota_mod
        try:
            snapshot = fetch_account_quota(token, project_id, email=account.email, timeout=6.0)
        except Exception as exc:
            print(f"  {account.email}: quota unavailable ({exc})")
            continue
        plan = snapshot.get("plan")
        groups = snapshot.get("groups") or []
        models = snapshot.get("models") or []
        low = [m for m in models if _quota_mod.quota_is_low(m)]
        print(f"  {account.email}: plan={plan or '?'}")
        if groups:
            for group in groups:
                buckets = ", ".join(
                    f"{b['displayName']} {_quota_mod.percent_label(b.get('remainingFraction'))}"
                    for b in group.get("buckets", [])
                )
                print(f"    {group['displayName']} — {buckets}")
        else:
            print(f"    {len(models)} models advertised, {len(low)} exhausted")


def _print_quota_status(registry: "AntigravityAccountRegistry", account: Any) -> None:
    """Append a compact quota line to the status output; never raise."""
    if account is None:
        return
    mgr = AntigravityAuthManager(account_id=account.account_id, registry=registry)
    try:
        token, project_id = mgr.get_credentials()
    except Exception as exc:
        print(f"  quota: unavailable ({exc})")
        return
    try:
        from .models import fetch_account_quota
        from . import quota as _quota_mod
    except ImportError:
        from models import fetch_account_quota
        import quota as _quota_mod

    try:
        snapshot = fetch_account_quota(token, project_id, timeout=6.0, email=account.email)
        plan = snapshot.get("plan")
        if plan:
            print(f"  plan: {plan}")
        # Summarise the aggregate groups when present (paid tier), else the
        # per-model view, so free-tier accounts still see something concrete.
        groups = snapshot.get("groups") or []
        if groups:
            for group in groups:
                buckets = ", ".join(
                    f"{b['displayName']} {_quota_mod.percent_label(b.get('remainingFraction'))}"
                    for b in group.get("buckets", [])
                )
                print(f"  quota: {group['displayName']} — {buckets}")
        else:
            if snapshot.get("groupError"):
                print("  quota: per-model only (aggregate needs a paid subscription)")
            low = [
                m for m in snapshot.get("models", [])
                if _quota_mod.quota_is_low(m)
            ]
            n = len(snapshot.get("models", []))
            print(f"  quota: {n} models advertised, {len(low)} exhausted")
    except Exception as exc:
        print(f"  quota: unavailable ({exc})")


def _cli_quota(registry: AntigravityAccountRegistry) -> None:
    """``auth.py quota [--json]`` — measure the active account's remaining quota.

    Read-only: this never touches the registry or a token, it only reports what
    Antigravity currently says. An unreachable relay or an unauthenticated
    account is reported as such rather than shown as "0% left" — an unknown
    quota must stay visibly unknown.
    """
    import sys as _sys

    want_json = "--json" in _sys.argv[2:]
    want_all = "--all" in _sys.argv[2:]

    if want_all:
        accounts = registry.list_accounts()
        if not accounts:
            print("Quota: no accounts registered.")
            return
        snapshots = []
        for account in accounts:
            mgr = AntigravityAuthManager(account_id=account.account_id, registry=registry)
            try:
                token, project_id = mgr.get_credentials()
            except Exception as exc:
                print(f"{account.email}: credentials unavailable ({exc})")
                continue
            try:
                from .models import fetch_account_quota
                from . import quota as _quota_mod
            except ImportError:
                from models import fetch_account_quota
                import quota as _quota_mod
            try:
                snapshot = fetch_account_quota(token, project_id, email=account.email)
            except Exception as exc:
                print(f"{account.email}: Antigravity unreachable ({exc})")
                continue
            if want_json:
                snapshots.append(snapshot)
                continue
            plan = snapshot.get("plan")
            groups = snapshot.get("groups") or []
            models = snapshot.get("models") or []
            low = [m for m in models if _quota_mod.quota_is_low(m)]
            print(f"{account.email}: plan={plan or '?'}")
            if groups:
                for group in groups:
                    buckets = ", ".join(
                        f"{b['displayName']} {_quota_mod.percent_label(b.get('remainingFraction'))}"
                        for b in group.get("buckets", [])
                    )
                    print(f"  {group['displayName']} — {buckets}")
            else:
                print(f"  {len(models)} models advertised, {len(low)} exhausted")
        if want_json:
            print(json.dumps(snapshots, indent=2))
        return

    account = registry.get_account()
    if account is None:
        if registry.account_count == 0:
            msg = "no accounts registered"
        else:
            msg = "no active account"
        if want_json:
            print(json.dumps({"ok": False, "error": msg}, indent=2))
        else:
            print(f"Quota: {msg}.")
            print("      Run 'hermes auth add antigravity --type oauth' to authenticate an account")
        return

    mgr = AntigravityAuthManager(account_id=account.account_id, registry=registry)
    try:
        token, project_id = mgr.get_credentials()
    except Exception as exc:
        if want_json:
            print(json.dumps({"ok": False, "error": f"credentials unavailable: {exc}"}, indent=2))
        else:
            print(f"Quota: could not resolve credentials for {account.email} ({exc}).")
        return

    try:
        from .models import fetch_account_quota
        from . import quota as _quota_mod
    except ImportError:
        from models import fetch_account_quota
        import quota as _quota_mod

    try:
        snapshot = fetch_account_quota(token, project_id, email=account.email)
    except Exception as exc:
        if want_json:
            print(json.dumps({"ok": False, "error": f"quota fetch failed: {exc}"}, indent=2))
        else:
            print(f"Quota: Antigravity unreachable ({exc}).")
        return

    if want_json:
        print(json.dumps(snapshot, indent=2))
        return

    print(_quota_mod.format_quota_report(
        account_email=account.email,
        plan=snapshot.get("plan"),
        groups=snapshot.get("groups", []),
        models=snapshot.get("models", []),
        group_error=snapshot.get("groupError"),
        now=snapshot.get("fetchedAt", time.time()),
    ))


def cli_main() -> None:
    """CLI entry point for account management (fallback when hermes auth is unavailable)."""
    import sys

    args = sys.argv[1:]
    registry = AntigravityAccountRegistry()

    if not args or args[0] in ("login", "add"):
        # Interactive login — adds a new account or updates existing
        email_hint = args[1] if len(args) > 1 else None
        mgr = AntigravityAuthManager(registry=registry)
        mgr.login_interactive(email_hint=email_hint)

    elif args[0] == "status":
        if registry.account_count == 0:
            print("Status: no accounts registered")
            print("      Run 'hermes auth add antigravity --type oauth' to authenticate an account")
            return

        account = registry.get_account()
        if not account:
            print("Status: no active account")
            return

        mgr = AntigravityAuthManager(account_id=account.account_id, registry=registry)
        try:
            t, p = mgr.get_credentials()
            rem = int(mgr.credentials.get("expires_at", 0) - time.time())
            print("Status  : Connected")
            print(f"Account : {account.email}")
            print(f"ID      : {account.account_id}")
            print(f"Project : {p}")
            print(f"Token   : {t[:15]}... (expires in {rem}s)")
        except Exception as e:
            print(f"Status  : Not connected ({e})")
            print(f"Account : {account.email}")
            print(f"ID      : {account.account_id}")

    elif args[0] == "quota":
        _cli_quota(registry)

    elif args[0] in ("list", "ls"):
        accounts = registry.list_accounts()
        if not accounts:
            print("No accounts registered.")
            print("Run 'hermes auth add antigravity --type oauth' to authenticate an account.")
            return

        active_id = registry.active_account_id
        print(f"{'ACTIVE':<6} {'EMAIL':<30} {'ACCOUNT_ID':<18} {'EXPIRES':<12} {'PROJECT'}")
        print("-" * 90)
        for acc in accounts:
            is_active = "  *  " if acc.account_id == active_id else "     "
            expired_str = "expired" if acc.is_expired else "valid"
            proj = acc.credentials.get("project_id", "?")[:20]
            print(f"{is_active:<6} {acc.email:<30} {acc.account_id:<18} {expired_str:<12} {proj}")

    elif args[0] in ("switch", "set"):
        target = args[1] if len(args) > 1 else None
        if not target:
            print("Usage: auth.py switch <email|account_id>")
            return
        account = registry.set_active(target)
        if account:
            print(f"Active account: {account.email} ({account.account_id})")
        else:
            print(f"Account not found: {target}")

    elif args[0] in ("remove", "rm", "delete"):
        target = args[1] if len(args) > 1 else None
        if not target:
            print("Usage: auth.py remove <email|account_id>")
            return
        if registry.remove_account(target):
            print(f"Account removed: {target}")
        else:
            print(f"Account not found: {target}")

    elif args[0] == "clean":
        dry_run = "--dry-run" in args or "--dry_run" in args
        dedup = "--dedup" in args
        summary = registry.clean(dry_run=dry_run, dedup=dedup)
        title = "Registry cleanup (dry run — no changes written):" if dry_run else "Registry cleanup:"
        print(title)
        print(f"  accounts before : {summary['before']}")
        print(f"  removed         : {summary['removed']} (stale={summary['stale_removed']}, duplicates={summary['duplicates_removed']})")
        if summary["removed_ids"]:
            for aid in summary["removed_ids"]:
                print(f"    - {aid}")
        print(f"  accounts after  : {summary['after']}")
        if dry_run:
            print("  (no changes written)")
        return

    elif args[0] == "export":
        account = registry.get_account()
        if not account:
            print("No active account.")
            return
        print(f"export ANTIGRAVITY_ACCESS_TOKEN={account.credentials.get('access_token', '')}")
        print(f"export ANTIGRAVITY_REFRESH_TOKEN={account.credentials.get('refresh_token', '')}")
        print(f"export ANTIGRAVITY_PROJECT_ID={account.credentials.get('project_id', '')}")

    elif args[0] == "help":
        print("Google Antigravity multi-account manager for Hermes Agent")
        print()
        print("Commands (fallback — prefer 'hermes auth add antigravity'):")
        print("  login [email]     Authenticate a new account (or re-authenticate)")
        print("  status            Show the active account status")
        print("  quota [--json]    Measure remaining quota for the active account")
        print("  list              List all accounts")
        print("  switch <email>    Switch the active account")
        print("  remove <email>    Remove an account")
        print("  clean [--dry-run] [--dedup]  Clean stale/duplicate accounts")
        print("  export            Export the active account tokens (env format)")
        print("  help              Show this help")

    else:
        print(f"Unknown command: {args[0]}")
        print("Run 'auth.py help' for available commands.")


if __name__ == "__main__":
    cli_main()


def clean_registry(*args, **kwargs):
    try:
        from .accounts import clean_registry as _cr
    except Exception:
        from accounts import clean_registry as _cr
    return _cr(*args, **kwargs)
