# Google Antigravity ACP plugin for Hermes Agent

[![Release](https://img.shields.io/github/v/release/zeyxx/hermes-antigravity?sort=semver)](https://github.com/zeyxx/hermes-antigravity/releases)
[![PyPI](https://img.shields.io/pypi/v/hermes-antigravity)](https://pypi.org/project/hermes-antigravity/)
[![CI](https://github.com/zeyxx/hermes-antigravity/actions/workflows/ci.yml/badge.svg)](https://github.com/zeyxx/hermes-antigravity/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

[Version française](README.fr.md) · [Documentation](docs/index.md)

This plugin exposes Google Antigravity through the **official Antigravity CLI**
(`agy acp`) as the Hermes model provider `antigravity-acp` (alias `agy-acp`).
Hermes talks to the CLI over the Agent Client Protocol (ACP) through the core
`agent.acp_client` seam. The plugin stores and reads no credential; `agy` owns
its own sign-in.

> **Fork line release `fork-v3.1.0` (ACP-only).** This `fork/talaria` variant
> pairs with `zeyxx/hermes-agent:talaria/dev` @ `3a6e1568faf` (upstream `main`
> `b15b1618534` + six ACP commits) and adds session mode, opt-in `allow-once`
> permissions, `thought_level`, prompt-event/usage rendering and direct
> streaming. Those features need the paired fork core; on vanilla upstream core
> four fork-only tests fail by design (see [`FORK.md`](FORK.md)). The
> upstream-aligned release line remains `main` `v3.0.2`. v3.0.0 removed the
> previous direct-OAuth / Cloud Code Assist transport: it presented itself as
> Google's official client and led to account bans. This plugin no longer
> implements OAuth, token storage, or a wire client; it only drives the official
> CLI. Running agents through `agy` remains subject to Google's Antigravity
> terms — review them before use.

## Documentation

Start at the [documentation index](docs/index.md): [architecture](docs/architecture.md),
[compatibility](docs/compatibility.md), [migration v2 → v3](docs/migration-v2-to-v3.md),
[troubleshooting](docs/troubleshooting.md), [changelog](CHANGELOG.md), and
[live measurements](docs/measurements/2026-12-18-hermes-acp-relay-v3.0.1.md).

## Requirements

- Hermes Agent with `agent.acp_client` (**>= v0.22.6**; live measurements on
  stable v1.0.6).
- The official Antigravity CLI (`agy`) installed and signed in on this host.
  Run `agy` in a terminal to sign in; the plugin never performs that login.
- Python >= 3.10 for plugin packaging/tests. No third-party Python runtime
  dependencies.

## Install and activate

1. Install the plugin into your Hermes profile (clone tag `fork-v3.1.0` into
   `~/.hermes/plugins/model-providers/antigravity`, or use your plugin
   installer). Package artifacts are also published on PyPI as
   `hermes-antigravity`; the directory clone is the standard plugin install.
   ```bash
   git clone --branch fork-v3.1.0 --depth 1 \
     https://github.com/zeyxx/hermes-antigravity.git \
     ~/.hermes/plugins/model-providers/antigravity
   ```
2. Choose **Antigravity ACP (official CLI)** in `hermes model`, or set:
   ```yaml
   model:
     provider: antigravity-acp
     default: gemini-4-hydrogen
   ```
3. `hermes auth add antigravity-acp` only prints how to sign in with `agy`; it
   creates no credential-pool row.
4. Restart the gateway from a normal shell or service manager, then verify
   `hermes plugins list --plain` shows one antigravity row at v3.1.0 and a real
   chat turn succeeds.

### Environment overrides

- `ANTIGRAVITY_ACP_COMMAND` — CLI binary, default `agy`.
- `ANTIGRAVITY_ACP_ARGS` — argv suffix, default `acp` (whitespace-separated).
- `ANTIGRAVITY_ACP_MODE` — ACP session mode: `default`, `accept-edits`, `auto` or `plan` (default: agent default).
- `ANTIGRAVITY_ACP_THOUGHT_LEVEL` — ACP `thought_level` value when the agent advertises it: `low`, `medium`, `high` or `xhigh` (default: agent default).
- `ANTIGRAVITY_ACP_PERMISSION` — optional; only `allow-once` answers native ACP permission requests by selecting the offered `allow_once` option (`allow_always` is never selected; default cancels).

The Hermes core ACP client resolves these variables; plugin modules never read
`os.environ` directly.

## Security boundary

- No credentials are stored, read, or refreshed by this plugin.
- No direct HTTP/TLS client, OAuth flow, QR login, account registry, or token
  pool writes are shipped.
- No plugin module reads `os.environ`; the only legacy variable names retained
  are a child-environment scrub list so old `ANTIGRAVITY_CLIENT_ID` /
  `ANTIGRAVITY_CLIENT_SECRET` exports are not inherited by `agy`.
- The plugin only registers the public `ProviderProfile` for `antigravity-acp`;
  it does not modify Hermes core or present itself as a vendor client.

## What ACP gives you — and what it does not

The bridge declares its feature set explicitly in
[`capabilities.json`](capabilities.json) — print it with
`python3 tools/capabilities.py`. Summary:

- **Supported:** live model catalog and selection, usage reporting, idle-session
  reuse, direct streaming calls, the Hermes tool bridge (`<tool_call>` JSON
  blocks), the fs read/write bridge, and async-delegation event rendering
  (Hermes subagent results reach the ACP model as internal events with an
  authoritative state block).
- **Conditional:** `ANTIGRAVITY_ACP_MODE` session modes and
  `ANTIGRAVITY_ACP_THOUGHT_LEVEL` apply only when the session advertises them;
  native `agy` permission requests work only with
  `ANTIGRAVITY_ACP_PERMISSION=allow-once` and an offered `allow_once` option
  (default cancelled, `allow_always` never selected).
- **Not provided:** Hermes agent turns keep `acp://` providers non-streaming
  (the core policy; direct `stream=True` calls do stream); image input,
  `session/load`/`session/resume`, `session/cancel`, the ACP terminal
  capability and slash commands are unsupported.

The latest dated latency relay is
[`2026-12-18`](docs/measurements/2026-12-18-hermes-acp-relay-v3.0.1.md)
(single samples, not an SLA; see [measurements](docs/measurements/)). See
[Compatibility](docs/compatibility.md) for the full matrix and
[Troubleshooting](docs/troubleshooting.md) for diagnosis.

## Development

The suite uses only the standard library (no pytest):

```bash
export PYTHONPATH=".:$HOME/.hermes/hermes-agent"
python3 tools/run_tests.py
python3 tools/check_acp_only.py
python3 tools/check_release_version.py v3.0.2
uvx ruff@0.17.7 check .
hermes plugins validate --json .
```

`tools/check_acp_only.py` guards the boundary: removed direct modules must
stay absent, no root plugin module may read `os.environ`, and no direct
provider registration may return.

`tools/probe_agy_acp.py` produces an operator-run ACP report (`--dry-run` is
safe and launches nothing). Contributions follow [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT — see [`LICENSE`](LICENSE). Provenance and third-party attribution are
recorded in [`NOTICE`](NOTICE).
