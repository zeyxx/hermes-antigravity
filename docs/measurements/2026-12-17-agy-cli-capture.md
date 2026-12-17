# agy CLI wire capture — 2026-12-17 (operator run)

`agy 1.5.32`, operator's Linux x86-64 station. The operator ran a local capture
proxy (not committed; scratch script) around `agy models`:

- `HTTPS_PROXY` + `SSL_CERT_FILE` point the child at the local proxy.
- Only the three relay hosts (`daily-cloudcode-pa`, `daily-cloudcode-pa.sandbox`,
  `cloudcode-pa`) are TLS-terminated; every other host is a blind TCP tunnel
  (no decryption, no header logging).
- Only request line, header names and `User-Agent` are recorded. `Authorization`
  is never read or printed. Stub JSON answers; nothing is forwarded to Google.

## Fingerprint

All 21 relay requests carried the same `User-Agent`:

```text
antigravity/cli/1.5.32 (aidev_client; os_type=linux; arch=amd64; cl=1045645575; auth_method=consumer)
```

For comparison, 2026-10-10 (`agy 1.3.3`):
`antigravity/cli/1.3.3 (… cl=996823801 …)`. Same shape; version and `cl` moved.
`cl=1045645575` replaces `996823801`; `tools/probe_agy_fingerprint.py` (strings
scan on the 355 MB binary) finds no plain-text UA for 1.5.32 — live capture is
the reliable method.

Relay request header names (values withheld except UA):
`accept-encoding`, `authorization`, `content-length`, `content-type`, `host`,
`user-agent`, **`x-aicode-account-track`**. POSTs carry
`content-type`/`content-length`; the ten GETs do not. Every relay request — POST
and GET alike — carried `x-aicode-account-track`, absent from the 2026-10-10
capture. Its value was not captured by design (account-scoped);
`x-goog-api-client` remains absent. The port does not send it: its requests
answer 200 without it (2026-12-17 probe).

## Relay traffic observed

21 requests to `daily-cloudcode-pa.googleapis.com`:

| Method | Path | Count |
|---|---|---:|
| POST | `/v1internal:loadCodeAssist` | 2 |
| POST | `/v1internal:fetchUserInfo` | 1 |
| POST | `/v1internal:fetchAvailableModels` | 1 |
| POST | `/v1internal:retrieveUserQuotaSummary` | 3 |
| POST | `/v1internal:fetchAdminControls` | 1 |
| POST | `/v1internal:onboardUser` | 1 |
| POST | `/v1internal:listExperiments` | 2 |
| GET | `/v1internal/` | 10 |

## Non-relay hosts (blind TCP tunnel, not inspected)

7 `CONNECT` tunnels: `oauth2.googleapis.com` (1), `www.googleapis.com` (2),
`play.googleapis.com` (1), `registry.npmjs.org` (2),
`lh3.googleusercontent.com` (1).

- `agy models` refreshes its OAuth token itself at `oauth2.googleapis.com/token`
  before touching the relay. A proxy that stubs every host breaks the refresh:
  the CLI exits 1 with "Please sign in to view available models." and no relay
  request is ever sent (first attempt, 2026-12-17).
- The stub `{"models":{}}` for `fetchAvailableModels` left the CLI waiting —
  exit 1 "timed out waiting for available models" — but all relay headers were
  captured before the timeout.
- Telemetry goes to `play.googleapis.com/log`; the npm registry hits suggest an
  update/version check.
