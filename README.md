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
- `ANTIGRAVITY_ACP_MODE` — ACP session mode: `default`, `accept-edits`, `auto` or `plan` (default: agent default).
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

Measured on Hermes `v1.0.5+2.gb63cfb5` (core `111c23a3`) + `agy` 1.5.32.
See [`docs/measurements/2026-12-17-hermes-acp-relay.md`](docs/measurements/2026-12-17-hermes-acp-relay.md)
for the end-to-end runs and [`docs/measurements/2026-12-16-agy-acp.md`](docs/measurements/2026-12-16-agy-acp.md)
for the raw ACP probe.

- **Hermes tools are bridged as text:** the core serializes the conversation
  and Hermes tool schemas into the prompt (`agent/acp_openai_bridge.py`) and
  parses `<tool_call>` blocks back into OpenAI `tool_calls`. Live turns used
  Hermes `write_file` and `terminal` through the ACP provider with files
  verified on disk. `agy` keeps its own agent loop and tools; when the
  matching Hermes tool is not exposed, it can act with its native tools.
- **Native tools can still hit the permission wall:** `agy` may emit
  `session/request_permission` for its own gated edit/shell actions, and the
  core currently answers `cancelled` unconditionally
  (`agent/acp_client.py:566`) with no operator prompt. In the default
  tool-bridged path this was not reached; a gated native action would fail
  silently. Context matters: some native actions run without asking.
- **Model list is live and CLI-dependent:** `session/new` advertises the
  models; there is no static fallback catalogue.
- **No real-time streaming:** the ACP client buffers a turn and returns chunks
  after completion; `usage_update`/`tool_call_update` metadata is not
  propagated and reported token usage is zero.
- **One process per turn, heavy prompt:** measured **21.9 s** for a simple text
  reply and **38–41 s** for edit/shell turns with all default Hermes tool
  schemas serialized into the prompt (raw ACP TTFT medians were ~2.6 s).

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
