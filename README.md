# Google Antigravity ACP plugin for Hermes Agent

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

[Version française](README.fr.md)

This plugin exposes Google Antigravity through the **official Antigravity CLI**
(`agy acp`) as the Hermes model provider `antigravity-acp` (alias `agy-acp`).
Hermes talks to the CLI over the Agent Client Protocol (ACP) through the core
`agent.acp_client` seam. The plugin stores and reads no credential; `agy` owns
its own sign-in.

> **v3.0.0 — direct transport removed.** The previous direct-OAuth / Cloud Code
> Assist transport is gone. It presented itself as Google's official client
> and led to account bans. This plugin no longer implements OAuth, token
> storage, or a wire client; it only drives the official CLI. Running agents
> through `agy` is still subject to Google's Antigravity terms — review them
> before use.

## Requirements

- Hermes Agent with `agent.acp_client` (**>= v0.22.6**).
- The official Antigravity CLI (`agy`) installed and signed in on this host.
  Run `agy` in a terminal to sign in; the plugin never performs that login.

## Install and activate

1. Install the plugin into your Hermes profile (clone the repository into
   `~/.hermes/plugins/model-providers/antigravity`, or use your plugin
   installer).
2. Choose **Antigravity ACP (official CLI)** in `hermes model`, or set:
   ```yaml
   model:
     provider: antigravity-acp
   ```
3. `hermes auth add antigravity-acp` only prints how to sign in with `agy`; it
   creates no credential-pool row.

### Environment overrides

- `ANTIGRAVITY_ACP_COMMAND` — CLI binary, default `agy`.
- `ANTIGRAVITY_ACP_ARGS` — argv suffix, default `acp` (whitespace-separated).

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

- **No Hermes tool calling or system prompt:** `agy` owns the agent loop and
  executes its own tools; Hermes tools are not injected.
- **Permissions are decided by the CLI:** the core answers ACP permission
  requests `cancelled`; edits or shell commands may be silently refused or,
  outside a git working tree, executed without a prompt.
- **Model list is live and CLI-dependent:** `session/new` advertises the
  models; there is no static fallback catalogue.
- **No real-time streaming:** the ACP client buffers a turn and returns chunks
  after completion.
- **One process per turn:** startup and session creation add latency.

Measurements: [`docs/measurements/2026-12-16-agy-acp.md`](docs/measurements/2026-12-16-agy-acp.md).

## Development

The suite uses only the standard library (no pytest):

```bash
export PYTHONPATH=".:$HOME/.hermes/hermes-agent"
python3 tools/run_tests.py
python3 tools/check_acp_only.py
uvx ruff@0.17.7 check .
hermes plugins validate --json .
```

`tools/check_acp_only.py` guards the boundary: removed direct modules must
stay absent, no root plugin module may read `os.environ`, and no direct
provider registration may return.

`tools/probe_agy_acp.py` produces an operator-run ACP report (`--dry-run` is
safe and launches nothing).

## License

MIT — see [`LICENSE`](LICENSE).
