# Documentation index

`hermes-antigravity` is an ACP-only Hermes model-provider plugin that drives
the official Google Antigravity CLI (`agy acp`) as provider
`antigravity-acp`. It stores no credentials and ships no direct OAuth or
Cloud Code Assist transport.

| Document | Read it when |
|---|---|
| [Architecture](architecture.md) | You need to see where the plugin, Hermes core, and `agy` meet. |
| [Compatibility](compatibility.md) | You are checking Hermes, `agy`, model-id, or feature requirements. |
| [Migration v2 → v3](migration-v2-to-v3.md) | You are upgrading an older direct-transport install or fixing a duplicate plugin row. |
| [Troubleshooting](troubleshooting.md) | Login, model ids, plugin discovery, permissions, or latency are not behaving as expected. |
| [Decisions: ACP vs direct OAuth](decisions/2026-12-16-acp-vs-direct-oauth.md) | You want the rationale and measured trade-offs behind the ACP-only switch. |
| [Qualification: 2026-12-23 VM120](qualification/2026-12-23-vm120.md) | You want the bench, test counts, live evidence and declared limits for the current candidate. |
| [Measurements: 2026-12-31 `agy 1.6.7` exceptions](measurements/2026-12-31-agy-167-exceptions.md) | You hit silent `<truncated N bytes>` prompts, `list_resources` leaks, or native vision `#112`. |
| [Measurements: 2026-12-18 relay](measurements/2026-12-18-hermes-acp-relay-v3.0.1.md) | You want the earlier live timings, tool-bridge results, and fresh-HOME check. |
| [Measurements: 2026-12-17 relay](measurements/2026-12-17-hermes-acp-relay.md) | You need the earlier baseline for comparison. |
| [Measurements: raw ACP probe](measurements/2026-12-16-agy-acp.md) | You need the low-level `agy acp` protocol observations. |
| [Changelog](../CHANGELOG.md) | You need what changed between releases. |
| [Contributing](../CONTRIBUTING.md) | You are submitting code, tests, or docs. |
| [Security policy](../SECURITY.md) | You are reporting a vulnerability or checking the credential boundary. |

## Current status

- **Release:** v3.0.2 (GitHub + PyPI).
- **Unreleased SDK migration (after v3.0.2):** declares the profile through the
  public `hermes_sdk` Python SDK; requires Hermes `>= 1.1.0`, the first stable
  release shipping `hermes_sdk` (v1.1.0).
- **Provider:** `antigravity-acp` (alias `agy-acp`), ACP-only.
- **Credential owner:** `agy`; the plugin never reads or stores credentials.
- **Known upstream display issue:** `hermes plugins show` can print
  `Status: not enabled` for an implicitly active model provider in a fresh
  profile. `hermes plugins list` and actual turns work; see
  [Troubleshooting](troubleshooting.md).
