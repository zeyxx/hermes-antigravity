# Changelog

All notable changes to `hermes-antigravity`. Versions follow the tags in
[GitHub Releases](https://github.com/zeyxx/hermes-antigravity/releases).

## Unreleased — public SDK migration

### Changed

- Publish the `antigravity-acp` profile through `hermes_sdk`'s
  `plugin.model_provider()` factory instead of legacy provider registration.
- Remove the five `hermes_sdk` usage drifts: SDK `Plugin` declaration, no
  `providers.register_provider`, no `providers.base.ProviderProfile` or
  `agent.acp_client.ACPClient` imports, and no `providers` import in the test
  runner.
- Launch overrides (`ANTIGRAVITY_ACP_COMMAND` / `ANTIGRAVITY_ACP_ARGS`) are
  declared in `optional_env` and read through the SDK's profile-scoped secret
  reader for discovery/setup; child environments use the SDK allowlist.
- Requires Hermes Agent `>= 1.1.0`, the first stable release shipping
  `hermes_sdk` (2026-12-23); verified against v1.1.0. Earlier releases such as
  v1.0.8 lack the SDK.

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
