# Google Antigravity ACP plugin for Hermes Agent

[![Release](https://img.shields.io/github/v/release/zeyxx/hermes-antigravity?sort=semver)](https://github.com/zeyxx/hermes-antigravity/releases)
[![PyPI](https://img.shields.io/pypi/v/hermes-antigravity)](https://pypi.org/project/hermes-antigravity/)
[![CI](https://github.com/zeyxx/hermes-antigravity/actions/workflows/ci.yml/badge.svg)](https://github.com/zeyxx/hermes-antigravity/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

[Version française](README.fr.md) · [Documentation](docs/index.md)

This plugin exposes Google Antigravity through the **official Antigravity CLI**
(`agy acp`) as the Hermes model provider `antigravity-acp` (alias `agy-acp`).
Hermes talks to the CLI over the Agent Client Protocol (ACP) through the public
Hermes Python SDK's built-in ACP client (`hermes_sdk`). The plugin stores and
reads no credential; `agy` owns its own sign-in.

> **Fork line (`fork/talaria`, manifest `3.3.0` — SDK migration + MCP bridge + `/acp` hot switch + `oo7` session keyring).** This
> variant pairs with `zeyxx/hermes-agent:talaria/dev` @ `30df7891e3` (upstream
> `v1.1.0` + six fork ACP commits + core MCP bridge + `/acp` runtime override + isolated D-Bus/setup errors). It keeps the fork hooks:
> `ANTIGRAVITY_ACP_MODE`, `ANTIGRAVITY_ACP_THOUGHT_LEVEL`,
> `ANTIGRAVITY_ACP_PERMISSION`, event-aware prompt rendering, and the core
> Parked-MCP bridge when the core exposes it. The last tagged release,
> `fork-v3.3.0`, predates PR #114; the upstream-aligned line is `main`. v3.0.0
> removed the previous direct-OAuth / Cloud Code Assist transport: it presented
> itself as Google's official client and led to account bans. Running agents
> through `agy` remains subject to Google's Antigravity terms.

## Documentation

Start at the [documentation index](docs/index.md): [architecture](docs/architecture.md),
[compatibility](docs/compatibility.md), [migration v2 → v3](docs/migration-v2-to-v3.md),
[troubleshooting](docs/troubleshooting.md), [changelog](CHANGELOG.md),
[`FORK.md`](FORK.md), and [live measurements](docs/measurements/2026-12-18-hermes-acp-relay-v3.0.1.md).

## Requirements

- Hermes Agent `>= 1.1.0`, the first stable release shipping the public
  `hermes_sdk` Python SDK (verified against v1.1.0). The fork line pairs with
  `talaria/dev` @ `30df7891e3` for the fork-only hooks, MCP bridge, `/acp`
  hot switch, and isolated `DBUS_SESSION_BUS_ADDRESS` propagation.
- The official Antigravity CLI (`agy`) installed and signed in on this host.
  Run `agy` in a terminal to sign in; the plugin never performs that login.
- Python >= 3.10 for plugin packaging/tests. No third-party Python runtime
  dependencies.

## Install and activate

1. Install the plugin into your Hermes profile. Until the next fork tag is
   published, clone the `fork/talaria` branch into
   `~/.hermes/plugins/model-providers/antigravity`, or use your plugin installer:
   ```bash
   git clone --branch fork/talaria --depth 1 \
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
   `hermes plugins list --plain` shows one antigravity row and a real chat turn
   succeeds. On a fork station install, `python3 tools/update_station.py`
   (preview with `--dry-run`) updates the paired core and pinned plugin under
   Hermes's `.hermes-update-in-progress` update fence.

### Environment overrides

- `ANTIGRAVITY_ACP_COMMAND` — CLI binary, default `agy`.
- `ANTIGRAVITY_ACP_ARGS` — argv suffix, default `acp` (whitespace-separated).
- `ANTIGRAVITY_ACP_MODE` — ACP session mode when the session advertises it:
  `default`, `accept-edits`, `auto` or `plan` (default: agent default).
- `ANTIGRAVITY_ACP_THOUGHT_LEVEL` — ACP `thought_level` value when the session
  advertises it: `low`, `medium`, `high` or `xhigh` (default: agent default).
- `ANTIGRAVITY_ACP_PERMISSION` — opt-in native permissions: only `allow-once`
  selects an offered `allow_once` option outside the MCP bridge (`allow_always`
  is never selected; default cancels; bridge sessions answer only verified
  Hermes MCP calls).

The Hermes host resolves command/args through the SDK's profile-scoped reader
(declared under `optional_env`); the fork session hooks are read by the paired
core ACP client. Plugin modules never read `os.environ` directly.

Where `DBUS_SESSION_BUS_ADDRESS` is set for the Hermes profile, the SDK
forwards it to Antigravity's ACP subprocess so `agy` can reach the session
keyring. This does not start or unlock a keyring, and does not change the
environment policy for other providers; their own policies may still pass a bus
address. An accessible, unlocked keyring can expose credentials to `agy`.

Set a valid, non-empty address for the serving profile, or leave it unset. Some
cores pass an empty value through; its effect on `agy` has not been
verified. In multiplexed setups, the serving profile must supply its own bus
address. Outside multiplexing, the SDK can fall back to the process environment.
This plugin does not derive an address from `XDG_RUNTIME_DIR`. Access to the
session bus can also expose other services on that bus to `agy`.

### Hot switch (no restart)

With the paired core, change ACP settings for the next turn from the CLI or a
gateway chat, without editing the gateway environment or restarting it:

```text
/acp status
/acp mode plan
/acp thought xhigh
/acp reset mode
```

Overrides are profile-scoped, win over `ANTIGRAVITY_ACP_MODE` /
`ANTIGRAVITY_ACP_THOUGHT_LEVEL`, and `reset` falls back to the environment or
agent default. Only values the ACP session advertises are applied. On an older
core the command is absent and the environment variables remain the only knob.

### Account quota reporting

Separate from per-completion token usage reporting (`usage_reporting`), this
plugin exposes account quota windows in `/status` and low-quota chips on demand
(`fetch_mode="on_demand"`, `display_mode="low_only"`, `show_in_status=True`).

- Requires the official `agy` CLI to be installed, signed in, and support
  `agy usage --json`.
- Runs with the profile's scrubbed ACP child environment (`20 s` timeout, no
  direct OAuth calls) and never echoes raw CLI output on failure.
- If the CLI is missing, lacks `agy usage --json`, is not signed in, or cannot
  reach its token store in that environment, account quota reports an
  unavailable reason without affecting per-completion token usage.

## Security boundary

- No credentials are stored, read, or refreshed by this plugin.
- No direct HTTP/TLS client, OAuth flow, QR login, account registry, or token
  pool writes are shipped.
- No plugin module reads `os.environ`; the only legacy variable names retained
  are profile `secret_env_vars` used by the SDK child-environment policy so old
  `ANTIGRAVITY_CLIENT_ID` / `ANTIGRAVITY_CLIENT_SECRET` exports are not
  inherited by `agy`.
- The plugin publishes only the public `ProviderProfile` for `antigravity-acp`
  through `hermes_sdk`; it does not modify Hermes core or present itself as a
  vendor client.

## What ACP gives you — and what it does not

The bridge declares its feature set explicitly in
[`capabilities.json`](capabilities.json) — print it with
`python3 tools/capabilities.py`. Summary for this fork line:

- **Hermes tool bridge:** when the paired core exposes `AcpOptions.mcp_bridge`,
  Hermes tools travel over the loopback MCP bridge and the core stages a locked
  `hermes-bridge` custom agent (`tools: []`, `inheritMcp: false`) selected with
  `--agent`. On cores without the bridge, prompt-text tool schemas and
  `<tool_call>{...}</tool_call>` parsing remain the fallback.
- **Supported:** live model catalog and selection, usage reporting, idle-session
  reuse, direct streaming calls, the Parked-MCP tool bridge, and async-delegation
  event rendering (Hermes subagent results reach the ACP model as internal
  events with an authoritative state block).
- **Conditional:** `ANTIGRAVITY_ACP_MODE` and `ANTIGRAVITY_ACP_THOUGHT_LEVEL`
  apply only when the session advertises them. Image input is forwarded only
  through the paired core's MCP bridge when the session advertises
  `promptCapabilities.image` and an image-capable model is selected; the
  non-bridge prompt path remains text-only. `vision_analyze` tool images are
  handled by Hermes auxiliary vision; the plugin does not enable native MCP image
  results. The paired core also caps ACP prompts at 150,000 UTF-8 bytes before
  sending them to `agy`. Native `agy` permission requests are cancelled in
  bridge sessions; outside the bridge,
  `ANTIGRAVITY_ACP_PERMISSION=allow-once` selects an offered `allow_once` option
  only (`allow_always` is never selected).
- **Not provided:** Hermes agent turns keep `acp://` providers non-streaming
  (direct `stream=True` calls do stream); `session/load` / `session/resume`,
  `session/cancel`, the ACP terminal capability and slash commands are
  unsupported.

See [Compatibility](docs/compatibility.md) for the full matrix and
[Troubleshooting](docs/troubleshooting.md) for diagnosis.

## Development

The suite uses only the standard library (no pytest):

```bash
export PYTHONPATH=".:$HOME/.hermes/hermes-agent"
python3 tools/run_tests.py
python3 tools/check_acp_only.py
uvx ruff@0.17.7 check .
hermes plugins validate --json --require-sdk .
```

`tools/check_acp_only.py` guards the boundary: removed direct modules must
stay absent, no root plugin module may read `os.environ`, and no direct
provider registration may return.

`tools/probe_agy_acp.py` produces an operator-run ACP report (`--dry-run` is
safe and launches nothing). Contributions follow [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT — see [`LICENSE`](LICENSE). Provenance and third-party attribution are
recorded in [`NOTICE`](NOTICE).
