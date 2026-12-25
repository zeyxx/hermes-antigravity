# Changelog

All notable changes to `hermes-antigravity`. Versions follow the tags in
[GitHub Releases](https://github.com/zeyxx/hermes-antigravity/releases).

## [3.3.0] — 2026-12-25

### Added

- ACP hot switch via the paired core's `/acp` command (`status`, `mode <id>`,
  `thought <level>`, `reset [mode|thought]`): profile-scoped overrides apply on
  the next ACP turn without editing gateway environment variables or restarting
  the gateway. The plugin enables `ACPClient.enable_runtime_overrides()` by
  feature detection; overrides win over `ANTIGRAVITY_ACP_MODE` /
  `ANTIGRAVITY_ACP_THOUGHT_LEVEL` and reset falls back to env/default.
- Pairs with `zeyxx/hermes-agent:talaria/dev` @ `24fa208aee`.

## [3.2.0] — 2026-12-25

### Changed

- Migrate the fork-aligned `fork/talaria` line to the public `hermes_sdk`
  model-provider factory (SDK `Plugin` declaration, no
  `providers.register_provider`, no `providers.base.ProviderProfile` or
  `agent.acp_client.ACPClient` imports, and no `providers` import in the test
  runner).
- Requires Hermes Agent `>= 1.1.0`, the first stable release shipping
  `hermes_sdk` (verified against `v1.1.0`). Launch overrides
  (`ANTIGRAVITY_ACP_COMMAND` / `ANTIGRAVITY_ACP_ARGS`) and fork hook names
  are declared in `optional_env` and resolved through the SDK or paired core.
- Pairs with `zeyxx/hermes-agent:talaria/dev` @ `def31d7bcbd0` (upstream
  `v1.1.0` `064c0c9df2` + six fork ACP commits + core MCP bridge).
- Enable the core Parked-MCP bridge when the core exposes `AcpOptions.mcp_bridge`,
  `session_meta` and `bridge_workspace_files`: Hermes tools travel over the
  loopback MCP server and a locked `hermes-bridge` custom agent disables native
  CLI tools (`tools: []`, `inheritMcp: false`).
- Preserve fork hooks through the SDK client: `ANTIGRAVITY_ACP_MODE`,
  `ANTIGRAVITY_ACP_THOUGHT_LEVEL`, `ANTIGRAVITY_ACP_PERMISSION`, event-aware
  prompt rendering, prompt-result usage and live streaming.

## [3.1.0] — 2026-12-23

First tagged release of the TALARIA fork line (`fork/talaria`, tag
`fork-v3.1.0`), now superseded on the branch by the SDK migration and MCP
bridge. It paired with `zeyxx/hermes-agent:talaria/dev` @ `3a6e1568faf`
(upstream `main` `b15b1618534` + six ACP commits); the upstream-aligned
`main` line remained `v3.0.2`.

- ACP session mode (`ANTIGRAVITY_ACP_MODE`), opt-in native permissions
  (`ANTIGRAVITY_ACP_PERMISSION=allow-once`) and `thought_level`
  (`ANTIGRAVITY_ACP_THOUGHT_LEVEL`, low/medium/high/xhigh).
- Declared capability contract (`capabilities.json`, `tools/capabilities.py`):
  18 features marked supported / conditional / unsupported, with variant and
  paired-core metadata; tests guard the declaration against the profile.
- Non-interactive relay measurements and VM120 qualification (basic, stream,
  `plan` + `xhigh`, synchronous subagent delegation).

### Added

- `capabilities.json` declares what the Hermes ACP bridge supports, what depends on
  advertised session options or an opt-in, and what it does not provide
  (`tools/capabilities.py` prints it).
- `ANTIGRAVITY_ACP_MODE` selects an ACP session mode; `ANTIGRAVITY_ACP_PERMISSION=allow-once`
  answers native ACP permission requests with the offered `allow_once` option; and
  `ANTIGRAVITY_ACP_THOUGHT_LEVEL` selects the advertised `thought_level` config value
  (`low`, `medium`, `high`, `xhigh`).
- Prompt rendering keeps tool-call arguments, labels Hermes internal events as such, and
  follows finished background delegations with an authoritative state block.

### Fixed

- Keep the core's live ACP streaming and prompt-result usage reporting in the prompt override.

## [3.0.2] — 2026-12-20

### Fixed

- Expose live ACP models to `/model` and the Desktop picker by adding
  `AntigravityACPProfile.fetch_models()` delegating to `discover_models()`;
  add regression coverage through `provider_model_ids`.

## [3.0.1] — 2026-12-18

### Fixed

- Prevent duplicate plugin listing when cloned into
  `plugins/model-providers/antigravity`: remove the `[build-system]` table from
  `pyproject.toml` so Hermes's plugin manager loads the directory in place
  instead of installing an editable package with a second `antigravity` entry
  point. PEP 517 builds still produce wheel + sdist through the default
  setuptools backend.
- Add a regression test asserting the project does not opt into workspace
  packaging.

## [3.0.0] — 2026-12-18

### Changed

- **Breaking:** the plugin is ACP-only. The direct OAuth / Cloud Code Assist
  transport was removed after account-ban risk; it no longer implements OAuth,
  token storage, or a wire client.
- Requires Hermes Agent `>= 0.22.6` (`agent.acp_client`). Registers the
  `antigravity-acp` provider (alias `agy-acp`) and delegates login to the
  official `agy` CLI.
- Adds boundary and release gates: `tools/check_acp_only.py`,
  `tools/check_release_version.py`, bilingual README, measurements and
  decision records.

## [1.9.1] — 2026-12-17

- Last pre-ACP release; maintained the direct transport and upstream CLI
  fingerprint drift checks. Superseded by v3.0.0.
