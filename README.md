# Google Antigravity Provider Plugin for Hermes Agent

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

[🇬🇧 English Version](README.md) | [🇫🇷 Version Française](README.fr.md)

## ⚠️ Risk disclaimer — read BEFORE you sign in

This plugin authenticates with **Google Antigravity / Cloud Code Assist via OAuth
(PKCE)** and connects to `cloudcode-pa.googleapis.com` through **Antigravity OAuth,
not the official Antigravity CLI**.

**This is a breach of Google's Antigravity Terms of Service** (Google
Antigravity Additional Terms, §6):

> "You must not abuse, harm, interfere with, or disrupt the Service. This
> includes, but is not limited to, using the Service in connection with products
> not provided by us. Using third party software, tools, or services to access
> the Service (e.g. using OpenClaw with Antigravity OAuth) is a breach of this
> Agreement. Such actions may be grounds for suspension or termination of your
> Antigravity and/or Gemini CLI accounts."

Google states that this can lead to **suspension or termination of Antigravity
and/or Gemini CLI accounts**. The maintainer has experienced an account ban.
Enterprise accounts may be subject to different agreements; consult your administrator.

For third-party agents, Google recommends a [Google AI Studio API key or Gemini
Enterprise](https://antigravity.google/docs/faq#why-cant-i-use-third-party-software-such-as-claude-code-openclaw-or-opencode-with-my-antigravity-login).
These are separate services and may have their own pricing and terms. Read the
[Antigravity terms, section 6](https://antigravity.google/terms), before proceeding.

**This plugin is NOT in the official Hermes Agent provider catalog** (declined
2026-10-24 when it shipped Google's official Antigravity client fingerprint).
v2.0.0 removes the embedded client and moves token storage to Hermes's credential
pool; catalog admission still requires the upstream review. It is distributed from
this repository only.

A native inference provider plugin integrating **Google Antigravity / Cloud Code Assist** into **Hermes Agent** (`nousresearch/hermes-agent`). It enables running state-of-the-art Gemini and Claude models with full streaming support, native tool calling (function calling), and reasoning/thinking tokens.

The plugin uses Antigravity OAuth to access subscription models outside Google's official client. This access violates the terms described above; it is not a supported alternative to an API key.

**Provenance:** this plugin originated as a Python adaptation of the [`pi-antigravity`](https://github.com/Rahularya01/pi-antigravity) extension for the Pi Coding Agent by Rahul Arya ([@Rahularya01](https://github.com/Rahularya01)), re-architected as a native Hermes `ProviderProfile`. It is now maintained independently: wire behavior is validated directly against the official Antigravity CLI (measured fingerprint) and the live Cloud Code Assist relay (live model discovery, quota, retirement tags) — not by tracking pi-antigravity's advances. pi-antigravity remains credited below as the project that pioneered the reverse-engineering. Every wire constant is tracked in [`UPSTREAM_DRIFT.md`](UPSTREAM_DRIFT.md) so divergence from the measured reference is visible rather than silent. See [Acknowledgements & Provenance](#-acknowledgements--provenance).

## 🧪 ACP provider (`antigravity-acp`, opt-in)

The official Antigravity CLI ships an ACP server (`agy acp`). When the Hermes core provides
`agent.acp_client` (Hermes ≥ v0.22.6), this plugin registers a second, **opt-in** provider,
`antigravity-acp` (alias `agy-acp`), beside the direct-OAuth default. The decision record is
[`docs/decisions/2026-12-16-acp-vs-direct-oauth.md`](docs/decisions/2026-12-16-acp-vs-direct-oauth.md)
and the raw runs in [`docs/measurements/2026-12-16-agy-acp.md`](docs/measurements/2026-12-16-agy-acp.md).

### Enable it

1. Install the official Antigravity CLI and sign in with it (run `agy` in a terminal). The
   provider never signs you in and stores no credential: `hermes auth add antigravity-acp`
   only points you at `agy`.
2. Select "Antigravity ACP (official CLI)" in `hermes model`, or set
   `model.provider: antigravity-acp`.
3. Optional overrides: `ANTIGRAVITY_ACP_COMMAND` (binary, default `agy`) and
   `ANTIGRAVITY_ACP_ARGS` (argv tail, default `acp`).

### What you give up (measured on `agy` 1.5.30 → 1.5.32)

- **No Hermes tool calling.** `agy` owns the agent loop and runs its own tools; the Hermes
  tool surface and system prompt do not apply.
- **Permissions are not shown to you — and gating is context-dependent.** In a git-repo cwd,
  an `edit` and a non-read shell command (`printf hi > exec-test.txt`) each trigger
  `session/request_permission`, which Hermes' ACP client answers `cancelled`
  unconditionally — they fail silently. In a plain `/tmp` cwd an `edit` ran with no request
  at all; a read-only `ls -la` ran ungated everywhere. A client `allow` answer does unlock a
  gated edit (measured 2026-12-17), but Hermes core has no seam to ask you.
- **A different, version-dependent model list.** The picker asks `session/new` live and
  keeps no curated fallback; what it advertises moved from 4 ids (1.5.30) to 20 (1.5.32) and
  is not the relay catalogue above.
- **No real-time streaming.** The Hermes ACP client collects the whole turn, then returns
  the chunks.
- **Each turn spawns a process**: measured `session/new` ≈ 1.0–1.6 s and init ≈ 0.11–0.15 s
  (single samples).
- **Terms differ from the path this README warns about:** ACP drives the official CLI under
  your own `agy` sign-in. That is not a blanket permission for every use; read the
  Antigravity terms.

The numbers come from `tools/probe_agy_acp.py` — one JSON report per run; `--dry-run` prints
the (redacted) argv and spawns nothing. Live, it launches the signed-in `agy` and sends one
prompt: an operator gesture, not a test. `--permission-answer allow` selects the CLI's first
allow-class option instead of the default `cancelled` (Hermes core's behaviour today).

## 🏗️ Architecture

```text
┌─────────────────────────────────────────────────────────────┐
│                 Hermes Agent (AIAgent Loop)                 │
└──────────────────────────────┬──────────────────────────────┘
                               │ client.chat.completions.create()
                               ▼
┌─────────────────────────────────────────────────────────────┐
│           Hermes Antigravity Plugin (ProviderProfile)        │
│                                                             │
│  ┌──────────────────────┐        ┌───────────────────────┐  │
│  │       auth.py        │        │     translator.py     │  │
│  │  - OAuth 2.0 PKCE    │        │  - OpenAI <-> Google  │  │
│  │  - Token Auto-refresh│        │  - SSE Chunk Parser   │  │
│  │  - loadCodeAssist    │        │  - Thinking & Tools   │  │
│  └──────────┬───────────┘        └───────────▲───────────┘  │
│             │ Bearer Token                   │ SSE Stream   │
│             ▼                                │              │
│  ┌───────────────────────────────────────────┴───────────┐  │
│  │                  client.py (Transport)                │  │
│  │  POST /v1internal:streamGenerateContent?alt=sse       │  │
│  │  Failover: daily-cloudcode-pa -> cloudcode-pa         │  │
│  └───────────────────────────┬───────────────────────────┘  │
└──────────────────────────────┼──────────────────────────────┘
                               │ HTTPS (User-Agent: antigravity/cli)
                               ▼
┌─────────────────────────────────────────────────────────────┐
│           Google Cloud Code Assist / Antigravity API        │
│    (Gemini 3.8 Flash, Gemini 3.7, Claude Sonnet/Opus)       │
└─────────────────────────────────────────────────────────────┘
```
---

## 🚀 Features

- **Live Model Discovery (no hardcoded catalogue)**:
  - the picker calls `fetchAvailableModels` live, so served ids follow the account tier; the last measured set and retired ids live in [`UPSTREAM_DRIFT.md`](UPSTREAM_DRIFT.md) — a static list here would go stale;
  - a retired id can answer 403 with an HTML page rather than JSON — tracked in #67.
- **Model Routing**: public IDs map to the suffixed runtime IDs Google attributes quota on. Sending a bare public ID returns 429 even with quota remaining — the client routes automatically, per thinking effort.
- **System prompt as opening turn (#62)**: the Hermes prompt is sent as an opening `user` turn plus a `model: "Understood."` separator instead of `systemInstruction`, because the relay answers `429 RESOURCE_EXHAUSTED` to the prompt inside `systemInstruction` while quota is intact. The text is unchanged. Known limit: a fifth call in a long turn can still 429 (not isolated).
- **Session Envelope**: stable conversation/trajectory IDs plus request labels on every call, so multi-turn usage is attributed to one session.
- **Per-Model Output Caps**: `max_tokens` is clamped to each family ceiling (Claude 64000, gpt-oss 32768) instead of failing with HTTP 400.
- **Strict Schema Sanitization**: tool schemas are stripped of keywords Claude rejects (`anyOf`, `oneOf`, `allOf`, …) before declaration.
- **Native SSE Streaming & Thinking**: Server-Sent Events (SSE) streaming with live reasoning display (`delta.reasoning_content`) in the Hermes TUI and Gateway.
- **Bidirectional Tool Calling**: Transparent mapping of OpenAI JSON schemas to Google Cloud Code Assist function declarations and function responses.
> **v2.0.0 credential model (breaking):** the plugin no longer ships or defaults to
> Google's Antigravity desktop OAuth client and no longer keeps its own account file.
> Create your own Google Cloud **Desktop app** OAuth client, add
> `http://localhost:51121/oauth-callback` as a redirect URI, and export
> `ANTIGRAVITY_CLIENT_ID` / `ANTIGRAVITY_CLIENT_SECRET` before signing in. OAuth
> tokens live only in Hermes's credential pool (`$HERMES_HOME/auth.json`, managed by
> the core); the plugin reads and writes them exclusively through the documented
> credential-pool and provider auth hooks.

- **Hybrid Authentication**:
  - Account onboarding through the Hermes auth surface (`hermes auth add antigravity` and `hermes auth remove antigravity`).
  - Interactive Google OAuth 2.0 PKCE flow with local callback listener (`http://localhost:51121/oauth-callback`) and headless fallback; requires the user's own OAuth client.
  - Token persistence and rotation through Hermes's credential pool (`load_pool`/`PooledCredential`) and `ProviderProfile.refresh_credential`; the plugin keeps no side token file and never reads or writes `auth.json` directly.
- **Native Hermes Integration (`hermes model` & `/model`)**:
  - Interactive provider and model selection with persistent configuration in `~/.hermes/config.yaml`.
  - Native auth commands: `hermes auth add antigravity`, `hermes auth list`, `hermes auth status antigravity`, `hermes auth remove antigravity`.
  - **Live quota in status**: `hermes auth status antigravity` appends the account's remaining quota (plan, aggregate groups on paid tiers, per-model summary on free tier) read directly from Antigravity.
  - Multi-account rotation over the Hermes credential pool.
- **Network Resilience**: Automatic failover across candidate endpoints (`daily-cloudcode-pa.googleapis.com`, `daily-cloudcode-pa.sandbox.googleapis.com`, `cloudcode-pa.googleapis.com`) plus retry with backoff on transient HTTP 429.

---

## 📦 Installation & Discovery

> **Catalog status:** this plugin is **not** listed in the upstream Nous Research Hermes Agent provider catalog (declined 2026-10-24 when it shipped Google's official Antigravity client fingerprint). v2.0.0 removes that client and uses only the Hermes credential pool; an updated catalog submission still requires upstream review. Install instructions below.

### Requirements

**Hermes Agent v0.20.0 or newer.** This plugin delivers inference through
`ProviderProfile.create_client()`. On older cores that hook does not exist, so the
provider still loads and still appears in `hermes model`, but every request fails with
**HTTP 404** — the core quietly builds its own OpenAI-shaped client and POSTs it to the
Antigravity API, which does not speak that shape.

If requests 404 on a provider that looks correctly configured, check your core version
before anything else. The plugin logs an explicit error at load time when the hook is
missing.

**Option A — pip (recommended):**
```bash
pip install hermes-antigravity
```
Hermes Agent discovers the plugin automatically via its entry point.

**Option B — git clone (development / pinned revision):**
Clone this repository into your Hermes model providers plugin directory:

**Linux & macOS:**
```bash
git clone https://github.com/zeyxx/hermes-antigravity ~/.hermes/plugins/model-providers/antigravity
```

**Upgrading an existing install:** do not `cp` over it. The installed plugin is itself a
git clone and can hold commits or edits that exist nowhere else; a plain copy destroys
them with no diff and no error. Use the guarded sync instead:

```bash
./tools/sync-installed.sh --dry-run   # report what would change, write nothing
./tools/sync-installed.sh             # sync, refusing if the installed copy has local work
```

It refuses when the installed tree is dirty, when it has commits missing from its own
upstream, or when it sits at an unexpected revision — so work that exists only on that
machine becomes a loud failure instead of a silent loss. `--force` overrides, and the
message tells you what you would be discarding.

**Windows (PowerShell):**
```powershell
git clone https://github.com/zeyxx/hermes-antigravity "$env:USERPROFILE\.hermes\plugins\model-providers\antigravity"
```

Verify detection:
```bash
python3 -c "from providers import get_provider_profile; print(get_provider_profile('antigravity'))"
```

---

## 🔑 Authentication

### 0. Bring your own Google OAuth client (required)

The plugin ships no OAuth client identifier or secret. In Google Cloud Console:

1. Create (or reuse) a project and enable the required APIs.
2. Create an OAuth client of type **Desktop app**.
3. Add `http://localhost:51121/oauth-callback` as an authorized redirect URI.
4. Export the client ID/secret in the environment where Hermes runs:

```bash
export ANTIGRAVITY_CLIENT_ID="your-client-id.apps.googleusercontent.com"
export ANTIGRAVITY_CLIENT_SECRET="<your-client-secret>"
```

Secrets are read through Hermes's secret scope (`agent.secret_scope`); the values are
never stored in this repository or in a plugin file. Without both variables, `hermes
auth add antigravity` stops with an explicit error naming the missing variable.

### 1. Interactive via `hermes model` (Recommended)
Run:
```bash
hermes model
```
Select **Google Antigravity**. If not already authenticated, Hermes launches the interactive Google OAuth 2.0 PKCE flow directly in your terminal.

### 2. Standalone Authentication CLI
Both `hermes auth add antigravity` and the standalone interactive login display the
terms warning before starting OAuth. Non-interactive login is refused.
Authenticate or inspect status at any time:
```bash
# Check status
python3 ~/.hermes/plugins/model-providers/antigravity/auth.py status

# Measure remaining quota (read-only; also prints as JSON with --json)
python3 ~/.hermes/plugins/model-providers/antigravity/auth.py quota
python3 ~/.hermes/plugins/model-providers/antigravity/auth.py quota --json

# Run interactive OAuth login
python3 ~/.hermes/plugins/model-providers/antigravity/auth.py
```

### Headless / remote login (no loopback)

On a remote host your laptop browser can never reach the plugin's
`localhost:51121` callback. Ask for the manual flow explicitly:

```bash
ANTIGRAVITY_HEADLESS=1 hermes auth add antigravity
# or
python3 ~/.hermes/plugins/model-providers/antigravity/auth.py login --headless
```

The plugin then skips the loopback listener entirely: it prints the Google
URL, writes a QR PNG (`ANTIGRAVITY_QR_OUT`, default
`~/.hermes/cache/scratch/`), prints the same QR as terminal half-blocks, and
waits for the code or the full redirect URL pasted back. `ANTIGRAVITY_MANUAL=1`
is an accepted alias, and `ANTIGRAVITY_AUTH_CODE` (or `--code`) pre-fills the
value for a run with no prompt at all.

The QR is generated in-process by a vendored copy of Project Nayuki's
qrcodegen (`_qrgen.py`, MIT): no `qrcode`/`Pillow` dependency, no external
binary, and **the auth URL is never sent to a URL shortener or image
service** — the OAuth state and PKCE challenge stay on the machine.

Non-interactive runs stay refused unless you ask for headless mode: `cron`,
gateway and piped runs fail immediately instead of waiting on input nobody
can provide.

### 3. Environment Variables
- `ANTIGRAVITY_CLIENT_ID` / `ANTIGRAVITY_CLIENT_SECRET`: **required** user-owned Google Cloud Desktop OAuth client; read through Hermes's secret scope.
- `ANTIGRAVITY_HEADLESS` / `ANTIGRAVITY_MANUAL`: `1` uses the manual login flow (no loopback listener).
- `ANTIGRAVITY_AUTH_CODE`: pre-fill the authorization code for a non-interactive headless login.
- `ANTIGRAVITY_QR_OUT`: path for the QR PNG written during login.
- `ANTIGRAVITY_QUOTA_WARN_AT`: quota warning threshold.

### 4. Credential safety

**No OAuth client is embedded.** You create your own Google Cloud Desktop OAuth
client and supply `ANTIGRAVITY_CLIENT_ID` / `ANTIGRAVITY_CLIENT_SECRET`; the plugin
does not present itself as Google's or another vendor's client.

- **The credentials that *are* sensitive are the tokens, and they are never in this repository.** `ANTIGRAVITY_REFRESH_TOKEN` is a live account credential: keep it out of source control, issues and chat logs.
- **Tokens are stored by Hermes, not by the plugin.** OAuth rows live in the Hermes credential pool (`$HERMES_HOME/auth.json`), written and rotated through the core's `agent.credential_pool` public API and `ProviderProfile.refresh_credential`. The plugin keeps no `antigravity-accounts.json` and never reads or writes `auth.json` directly.
- **No token export command.**

If a scanner flags a token in a log, treat it as live and rotate it; there is no
embedded client value in this repository to whitelist.

Signing in requests these Google OAuth scopes:

| Scope | Why it's needed |
| --- | --- |
| `aicode` | Access to the Cloud Code Assist / Antigravity model catalog and endpoints |
| `cloud-platform` | General Cloud Code Assist API access |
| `userinfo.email`, `userinfo.profile` | Identify the signed-in Google account |
| `cclog` | Cloud Code Assist logging/telemetry endpoints used by the API |
| `experimentsandconfigs` | Server-side experiment and config flags for the API |

Review these permissions before approving access. If credentials expire or are revoked, run `hermes model` again and re-select Google Antigravity.

### 5. Multiple Hermes profiles

Plugin discovery is per profile. If you run Hermes with more than one profile
(`hermes -p <profile> ...`, or a `HERMES_HOME` override), link the plugin into each one:

```bash
for profile in work personal; do
  mkdir -p ~/.hermes/profiles/$profile/plugins/model-providers
  ln -s ~/.hermes/plugins/model-providers/antigravity \
          ~/.hermes/profiles/$profile/plugins/model-providers/antigravity
done
```

**Each profile keeps its own accounts.** The credential pool resolves through the
profile's own `HERMES_HOME`, so credentials never leak between profiles. Sign in once
per profile:

```bash
hermes -p work model     # then select Google Antigravity
hermes -p personal model # then select Google Antigravity
```

There is no plugin-side account file to symlink: sharing accounts across profiles is
done by the core's credential-pool/profile tooling, not by copying a token file.

---

## 🛠️ Usage with Hermes Agent

### Interactive Model Selection
```bash
hermes model
# or inside the interactive chat / TUI:
/model
```

### Direct CLI Invocation (One-Shot)
```bash
hermes -z "Explain this file in one concise sentence" --provider antigravity --model gemini-3.8-flash-tiered
```

### Persistent Configuration in `~/.hermes/config.yaml`
```yaml
model:
  provider: antigravity
  default: gemini-3.8-flash-tiered
  reasoning_effort: medium
```

---

## 🧪 Tests

Run the full suite (currently 96 tests — confirm with `--collect-only`, a module
that fails to import drops its tests silently):

```bash
export PYTHONPATH=".:$HOME/.hermes/hermes-agent"   # the plugin imports `providers` from the Hermes core
python3 tools/run_tests.py --collect-only
python3 tools/run_tests.py --min-tests "$(python3 tools/run_tests.py --collect-only)"
```

No pytest, no dependencies: the runner is standard library only (see
[`CONTRIBUTING.md`](CONTRIBUTING.md) for the full contributor workflow).

---

## TLS transport (detection surface)

The official `agy` client is a **Go** binary; this plugin speaks TLS through Python's stdlib `ssl`/OpenSSL with a default handshake. Their TLS ClientHello (and thus their JA3 fingerprint) differs, and that gap is **left as-is**: probed 2026-10-14, the relay answers 200 over the default handshake, so fingerprint tuning was removed (no mimicry without a measured need). The stdlib-vs-Go gap is still documented in `UPSTREAM_DRIFT.md` and measured by `tools/transport_check.py`. This does **not** make the integration ToS-compliant.

**Use at your own discretion and risk.** The authors of this plugin are not responsible for any consequences arising from its use.

---

## 🔄 Upstream drift

This plugin speaks Google's Cloud Code Assist API directly. Its references are the official `agy` CLI (wire fingerprint, measured live) and the live relay responses (model catalog, quota, retirement tags) — not a third-party reimplementation's release notes. Google moves; nothing compiles against it to notice.

**[`UPSTREAM_DRIFT.md`](UPSTREAM_DRIFT.md)** lists every wire field, its measured value,
and when it was last checked. Tests assert the plugin side, so a relay or CLI change shows up as a
red test rather than a silent degradation — the failure mode behind every real incident in
this plugin's history (a stale CLI fingerprint, a missing core hook).

`tools/check_upstream_drift.py` checks the official CLI fingerprint (version + build) against `models.py`; everything else in `UPSTREAM_DRIFT.md` is a dated manual measurement. If you change anything against the reference, update that file in the same PR.

## 🙏 Acknowledgements & Provenance

This project stands on the shoulders of giants. In open-source software, provenance and proper attribution are fundamental to sustainable, ethical collaboration.

The reverse-engineered protocol wire format, Google Cloud Code Assist endpoint discovery (`daily-cloudcode-pa.googleapis.com`), and OAuth PKCE integration patterns were originally pioneered and researched in TypeScript by **Rahul Arya** ([@Rahularya01](https://github.com/Rahularya01)) for the Pi Coding Agent:

- **Upstream Project**: [`Rahularya01/pi-antigravity`](https://github.com/Rahularya01/pi-antigravity)
- **Author**: Rahul Arya
- **Harness**: Pi Coding Agent ([`@earendil-works/pi`](https://github.com/earendil-works/pi))
- **License**: MIT

We ported, adapted, and re-architected these concepts into a native Python `model-provider` plugin implementing `ProviderProfile` for **Hermes Agent** (`nousresearch/hermes-agent`). Ported 1:1 from the TypeScript source: the public-to-runtime model routing table, the session/trajectory request envelope, the tool-schema stripping, the thought-signature handling for Gemini 3+, and the SSE streaming protocol.

That was the starting point. The plugin is now maintained independently of pi-antigravity's advances: the wire fingerprint is measured against the official CLI, the model catalog, quota and retirement signals are read from the live relay, and validation runs on Linux, macOS and Windows CI. All gratitude and credit for the foundational Cloud Code Assist discovery go to Rahul Arya and the Pi open-source community.

The headless login QR is generated by [`_qrgen.py`](_qrgen.py), a vendored, unmodified copy of **Project Nayuki's qrcodegen** (MIT, <https://www.nayuki.io/page/qr-code-generator-library>). It is kept byte-identical to upstream and excluded from lint/format so the provenance stays auditable.

---

## 📄 License

MIT License (c) 2026 zeyxx. Built for the Hermes Agent community.
