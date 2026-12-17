# Upstream drift tracker

This plugin speaks Google's Cloud Code Assist API directly. Its reference is the
**official Antigravity CLI** (wire fingerprint, measured live) and the **live relay
responses** (model catalog, quota, retirement tags). Nothing compiles against Google
to tell it when the relay moves, and three incidents in this repository were silent:
the relay degraded or 404'd without raising.

[`Rahularya01/pi-antigravity`](https://github.com/Rahularya01/pi-antigravity) (MIT)
pioneered the reverse-engineering this plugin originated from. It is **no longer
tracked**: `tools/check_upstream_drift.py` compares the plugin only against the
official CLI fingerprint, and the last pi-antigravity comparison is noted at the end.

## What is automatic and what is not

- `tools/check_upstream_drift.py` (the CI `drift` job) checks `CLI_VERSION` /
  `CLI_BUILD` in `models.py` against the official constants; `tests/test_models.py`
  pins the two tracker rows below to the same values.
- Everything else in this file is a **dated manual measurement**: update the row,
  `Since` and `Checked` in the same PR as the code that moves.
- Port-only rows are deliberately different from upstream — do not "fix" them.

### How to use this

1. Measure the official CLI / live relay (see "How the official CLI was measured").
2. On any mismatch against the reference: port the change, update the row and the
   `Checked` date, and open a PR. Never change a value here without changing the
   code that uses it.
3. To date a change, bisect upstream rather than reading its changelog:

```bash
git log --oneline -S '<exact old value or symbol>' -- src/   # commits that touched it
git log --oneline --reverse -S '<new symbol>' -- src/ | head -1   # when it appeared
git show <commit>^:<file> | grep '<symbol>'                  # confirm it was absent before
```

A changelog entry credits a *release*; the change lands in a specific commit. Reading
the changelog dated the envelope realignment to 0.9.0; `git log -S` put it at **0.5.0**
— six releases earlier. Always confirm with `git show <commit>^` that the value was
genuinely absent before, not merely renamed in the same diff.

## Status — current rows

| Field | Official CLI | hermes-antigravity | Since | Checked |
|---|---|---|---|---|
| CLI version | `1.5.32` | `1.5.32` | **measured** (2026-12-17; was `1.3.3` on 2026-10-10) | 2026-12-17 |
| CLI build (`cl=`) | `1045645575` | `1045645575` | **measured** (2026-12-17; was `996823801`) | 2026-12-17 |
| User-Agent shape | `antigravity/cli/<v> (aidev_client; os_type=; arch=; cl=; auth_method=consumer)` | same, host-derived `os_type`/`arch` | **0.5.0** | 2026-12-17 |
| Header `x-aicode-account-track` | sent on every relay request (value not captured) | **not sent** — relay answers 200 without it (2026-12-17) | — | 2026-12-17 |
| OAuth scopes | 6 scopes | same 6, same order | 0.1.0 | 2026-10-10 |
| OAuth callback | `http://localhost:51121/oauth-callback` | same | 0.1.0 | 2026-10-10 |
| OAuth client id | public desktop client | byte-identical | 0.1.0 | 2026-10-10 |
| Endpoint order | `daily-cloudcode-pa`, `…sandbox…`, `cloudcode-pa` | same | 0.1.0 | 2026-10-10 |
| Label `cli-version` | absent from labels | `antigravity/cli-version` | — | 2026-10-10 |
| Trajectory seed | `session:<id>` authoritative | `session:<id>` when forwarded, else first message | 0.8.1 / #12 | 2026-10-10 |
| Text sanitising | `sanitizeText` | same | 0.9.0 / #9 | 2026-10-10 |
| `$ref` schema resolution | local pointers | **port only** — see below | — | 2026-10-10 |
| Quota failover | `failoverToNextAccount` | `next_untried_account` | 0.8.0 / #13 | 2026-10-10 |
| Per-model quota (`quotaInfo`) | `remainingFraction`, `resetTime` | parsed in `quota.py`, measured via `fetch_account_quota` | 0.10.0 | 2026-10-10 |
| Aggregate quota (`retrieveUserQuotaSummary`) | groups/buckets, 403 on free-tier | `quota.parse_quota_groups`, best-effort | 0.10.0 | 2026-10-10 |
| Plan tier (`paidTier` over `currentTier`) | `planLabel` | `quota.plan_label` | 0.10.0 | 2026-10-10 |
| Model retirement tag (`tagTitle`) | `Leaving Soon` | filtered in `fetch_available_models` | 1.5.0 | 2026-10-10 |
| Account/tier-unavailable tag (`tagTitle`) | `Unavailable` (e.g. `gemini-4-argon-disabled`, gated behind paid AI Pro) | filtered in `fetch_available_models` (added 2026-10-23) | 1.5.0 | 2026-10-23 |
| Model ids served (`fetchAvailableModels`) | 20 ids measured 2026-12-17: `gemini-3.8-flash-tiered` (M322), `gemini-4-hydrogen-{low,medium,high,xhigh,sonar,tiered-high,tiered-xhigh}`, `gemini-3-flash`, `gemini-2.5-flash*`, `gemini-3.1-flash-*`, `gemini-3.5-flash-lite`, `gemini-nano-banana-3`, `claude-opus/sonnet-5-5-disabled`, `gemini-4-{carbon,neon}-disabled` | `DEFAULT_MODEL` + `FALLBACK_MODELS` = `gemini-3.8-flash-tiered`; `_STATIC_MODEL_ENUMS` equals the measured 20 ids and `MODEL_ROUTING` keeps only the served `gemini-3.8-flash` alias (both test-pinned to the measurement); discovery stays authoritative ([catalog 2026-12-17](docs/measurements/2026-12-17-relay-catalog.md)) | **post-1.9.0** | 2026-12-17 |
| `gemini-3.8-flash` / `-low` / `-medium` / `-high` | `-low`/`-medium`/`-high` not served (re-measured 2026-12-17: 403 HTML) | `MODEL_ROUTING["gemini-3.8-flash"]` now routes every effort to `gemini-3.8-flash-tiered`; dead `-low/-medium/-high` enum rows removed; the client surfaces a 403 HTML page distinctly (#67) | **post-1.9.0** | 2026-12-17 |
| ACP `session/new` model list | 20 ids on 1.5.32 (4 ids on 1.5.30) — moves with the CLI version | live `discover_models()` only; `static_models=()`, `fallback_models=()` | **1.9.0** | 2026-12-16 |
| ACP permission request | `edit` → `session/request_permission`; `execute` (`ls -la`) ran without one | core answers `cancelled` (no Hermes seam); the edit fails | **1.9.0** | 2026-12-16 |
| System prompt placement (#62) | not measured | `systemInstruction` moved into an opening `user` turn + `model: "Understood."` separator, applied in `client.py` | **post-1.9.0** | 2026-12-17 |

## ACP (`agy acp`) — measured 2026-12-16

The opt-in `antigravity-acp` provider (`acp.py`, requires Hermes core
`agent.acp_client` ≥ v0.22.6) is measured in
[`docs/measurements/2026-12-16-agy-acp.md`](docs/measurements/2026-12-16-agy-acp.md):
raw runs, timings, permission behaviour and the open questions. The two ACP rows
above are kept here because they move with the CLI version. Manual rows;
`check_upstream_drift.py` does not read them.

## How the official CLI was measured

The official CLI fingerprint was **first** captured on 2026-10-10 (`1.3.3`) and
**re-measured 2026-12-17** (`1.5.32`, `cl=1045645575`) on the operator's Linux
host (x86-64) by running `agy models` through a local capture proxy that
terminates TLS with a self-signed CA injected via `SSL_CERT_FILE`. The proxy
logs only the request line and header names (Authorization never read) and
returns a stub response; nothing is forwarded to Google and no inference
request is completed. Full evidence: [capture 2026-12-17](docs/measurements/2026-12-17-agy-cli-capture.md).

Capture recipe (network-dependent; `agy` may pin certificates, so it may fail):
generate a local CA and server cert for the relay hosts, run a terminating
proxy there, point `agy` at it with `HTTPS_PROXY`, trust the CA via
`SSL_CERT_FILE`, then read the `User-Agent` from a relay request
(`fetchAvailableModels` or `streamGenerateContent`). Non-relay hosts MUST be
blind-tunnelled: on 2026-12-17 a proxy that stubbed every host broke `agy`'s own
OAuth refresh at `oauth2.googleapis.com/token` before any relay request was
sent. The non-network fallback is `tools/probe_agy_fingerprint.py` (strings
only; on the 1.5.32 binary it finds no plain-text UA — live capture is required).

Captured User-Agent (2026-12-17, 21 relay requests, all identical):

```text
antigravity/cli/1.5.32 (aidev_client; os_type=linux; arch=amd64; cl=1045645575; auth_method=consumer)
```

Earlier capture (2026-10-10): `antigravity/cli/1.3.3 (… cl=996823801 …)`.

Endpoints observed 2026-12-17: `v1internal:loadCodeAssist`, `fetchUserInfo`,
`fetchAvailableModels`, `retrieveUserQuotaSummary`, `fetchAdminControls`,
`onboardUser`, `listExperiments` (plus `GET /v1internal/` health probes) on
`daily-cloudcode-pa.googleapis.com`. Non-relay hosts tunneled:
`oauth2.googleapis.com`, `www.googleapis.com`, `play.googleapis.com`,
`registry.npmjs.org`, `lh3.googleusercontent.com`. Relay header names:
`accept-encoding`, `authorization`, `content-type`/`content-length` (POSTs),
`host`, `user-agent`, and **`x-aicode-account-track`** on every request (new
since 2026-10-10; value withheld, account-scoped; the relay answers 200 without
it, so the port does not send it). `X-Goog-Api-Client` still absent.

At 1.3.3 the binary (214 MB) contained `996823801` in build metadata
(`googlefile:/google_src/files/996823801/`, `changelist 996823801`); the 1.5.32
binary (355 MB) exposes no plain-text UA to the strings probe.

## TLS transport divergence (issue #35) — tuning removed

The wire constants above are only half the identity: the transport differs too.
`agy` is a Go binary; this port speaks TLS through Python's stdlib
`ssl`/OpenSSL with a **default handshake**. Their ClientHello (hence JA3)
differs, and a JA3 is a cheap server-side signal to correlate a non-official
client. That gap is now **accepted, not narrowed**: probed 2026-10-14, the
relay answers 200 (`PONG` on `streamGenerateContent`) over a default stdlib
handshake, so `tls_profile.py` was deleted and the tuning tests replaced by
neutral-transport guards (`tests/test_tls_profile.py` pins the absence of
tuning — any reintroduced knob fails loudly).

Same-host capture, 2026-10-10, Linux x86-64, Python 3.14.7 / OpenSSL 3.5.8,
both dialing `daily-cloudcode-pa.googleapis.com` (kept as reference):

| Field | agy (Go) | urllib default (= production since 2026-10-14) |
|---|---|---|
| Cipher count | 13 | 17 |
| ALPN | (none) | `http/1.1` |
| Supported groups | `4588,4587,4589,29,23,24,25` | `4588,29,23,30,24,25,256,257` |
| JA3 MD5 | `9b7dcdf3f997f1fb7b4409c94cb7ef36` | `a1ebe7f90a577e9399eaa60be3c67721` |

**Critical correction (dhaern review):** agy sends **no ALPN** toward
`daily-cloudcode-pa.googleapis.com`. The earlier measurement of `h2,http/1.1` was
from agy talking to `antigravity-unleash.goog` and `play.googleapis.com`, not the
inference host.

The removed `tls_profile.py` used to narrow the cipher list toward Go's
(13 suites, Go order) and drop extensions agy does not send. It **could not**
reach parity anyway: Python's public SSL API exposes neither the ordered
supported-groups list (Go carries the PQC hybrids `4587`/`4589`; Python's
carries P-256/P-384 instead) nor the extension order. Those two fields
dominate the JA3, so an exact Go fingerprint was never achievable in stdlib —
one more reason the tuning was not worth its mimicry cost. The remaining gap
does not change the ToS position (see README disclaimer — the OAuth use
itself is the violation).

`tests/test_tls_profile.py` now pins the neutral transport (no tuning knob
may exist), and `tools/transport_check.py` measures the production default
handshake against the contract below.

## Transport parity contract

`transport_contract.json` defines 7 TLS axes (JA3, ALPN, cipher count/order,
supported groups, extension order, EC point formats), each with an expected
value measured from `agy`, a tolerance, and a weight. `tools/transport_check.py`
measures the plugin's active transport and compares against the contract.

Two modes:
- **permissive** — log divergence, never block (default). Always operational.
- **strict** — fail-closed. Exit 1 on any axis beyond tolerance.

Current status (stdlib backend):
- 1/7 axes matched (ALPN only)
- 6/7 diverged — all reachable by a Go sidecar with `utls` replay

`utls` (refraction-networking/utls) can replay a captured `agy` ClientHello
byte-for-byte, achieving 100% JA3 parity. A Go sidecar using `utls` is the
path to full transport parity; stdlib cannot reach it.

## Known divergences (read before porting)

**Envelope realignment — upstream 0.5.0 (`ac1a393`), not yet ported.** Upstream moved
from prefixed keys (`antigravity/step`) to unprefixed ones (`last_step_index`,
`trajectory_id`), changed `requestId` to a path-shaped `agent/…` form, made
`sessionId` a fresh random int64 per request, and added `last_execution_id` on later
turns (0.8.1). The commit message was "align generate requests with the current
Antigravity hub client" — i.e. the hub changed, and the client followed.

This is **six releases old**, not one: the gap was invisible because nothing compared
the two shapes. It is one coherent change and should land as **one PR**, not a drip of
label renames. Until it does, this port sends an envelope that current upstream no
longer sends. Tests still pass because they assert our shape, not agreement with
upstream — which is the whole reason this file exists.

| Field | Official CLI (0.5.0) | hermes-antigravity today | Checked |
|---|---|---|---|
| `requestId` | `agent/<conv>/<ms>/<traj>/<step>` | `<traj>-<reqIdx>-<step>` | 2026-10-10 |
| Label `last_step_index` | present | `antigravity/last-step-index` | 2026-10-10 |
| Label `request_id` | `<traj>-<requestIndex>` | absent | 2026-10-10 |
| Label `trajectory_id` | present | absent | 2026-10-10 |
| Label `model_enum` | present | `antigravity/model` | 2026-10-10 |
| Label `used_claude` | `"true"`/`"false"` always | `antigravity/provider` only when Claude | 2026-10-10 |
| Label `used_claude_conservative` | `"true"`/`"false"` always | absent | 2026-10-10 |
| Label `used_non_gemini_model` | `"true"`/`"false"` always | absent | 2026-10-10 |
| Label `last_execution_id` | present when `step > 1` | absent | 2026-10-10 |
| `sessionId` | random int64, per request | stable `conversationId` — kept deliberately, see below | 2026-10-10 |

## Deliberately port-only

| Behaviour | Why |
|---|---|
| `$ref` JSON Schema resolution | Pi resolves local schema pointers before serialising. Hermes passes tool schemas straight through, so the plugin sanitises in place instead. Do not port Pi's resolver without first checking whether Hermes ever emits `$ref`. |
| Stable `sessionId` | Upstream mints a fresh id per request. Hermes threads a session through the whole call, so a stable id gives better grouping. Revisit if per-request is ever shown to be required. |
| Host-derived `os_type`/`arch` | Upstream hardcodes `linux`/`amd64`; this port reports the real host. Strictly more correct. |

## Verification

```bash
# the port side is asserted; a red test means upstream moved or someone edited a value here
export PYTHONPATH=".:$HOME/.hermes/hermes-agent"
python3 tools/run_tests.py --min-tests "$(python3 tools/run_tests.py --collect-only)"
```

Last pi-antigravity comparison: 0.9.0 (`a3d8cab`, 2026-09-30); no longer tracked.
