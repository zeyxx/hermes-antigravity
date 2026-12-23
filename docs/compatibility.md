# Compatibility and known limits

## Supported versions

| Component | Requirement / tested values |
|---|---|
| Plugin | `hermes-antigravity` v3.0.2 (ACP-only; direct transport removed in v3.0.0) |
| Hermes Agent | A release that ships the public `hermes_sdk` Python SDK; verified against upstream `main` (latest v1.0.8 does not include it yet) |
| Python | `>= 3.10` (plugin code); test host ran Python 3.14.9 |
| Antigravity CLI | official `agy` binary on `PATH` (or `ANTIGRAVITY_ACP_COMMAND`); tested with **1.6.0** and earlier 1.5.x |
| Sign-in | `agy` owns it; run `agy` interactively once on the host. The plugin never performs login. |

The unreleased SDK migration imports `hermes_sdk` at package load; no published
Hermes release ships it yet (latest v1.0.8 does not). The manifest's
`requires_hermes: ">=0.22.6"` floor remains to be raised when a Hermes release
with `hermes_sdk` exists; do not publish or install this migration on v1.0.8.
The package metadata is published on PyPI as `hermes-antigravity`, but the
normal plugin install remains a directory clone or the Hermes plugin installer
into `~/.hermes/plugins/model-providers/antigravity`.

## Model selection

`agy acp` advertises **base model ids** and a separate `thought_level` option.
Pass a base id to Hermes:

```bash
hermes chat --provider antigravity-acp -m gemini-4-hydrogen -q "Hello"
```

- Valid examples: `gemini-4-hydrogen`, `gemini-4-neon` (the CLI log shows the
  selected level, e.g. `Gemini 4 Hydrogen (High)`).
- Do not combine the level into the id (`gemini-4-hydrogen-high`,
  `gemini-4-neon-high`): `agy` reports the id as not offered and falls back to
  the session default.
- There is no static fallback catalogue in the plugin; the list comes from
  `session/new`.

## Known limits

- **No real-time streaming:** Hermes buffers the ACP turn and synthesizes
  chunks after completion; `usage_update` / `tool_call_update` metadata is not
  fully propagated and the reported token usage is zero.
- **Permission wall:** Hermes core v1.0.6 still answers
  `session/request_permission` with an unconditional `cancelled` outcome in
  `agent/acp_client.py` (line 566). The default bridged path offers Hermes
  tools, but a gated **native** `agy` action would fail silently. See Hermes
  issue #172256 and the measurement notes for tracking.
- **One process per turn + large prompt:** every turn spawns `agy acp` and pays
  a large tool-schema prompt. Latency is provider- and model-dependent; the
  [2026-12-18 measurements](measurements/2026-12-18-hermes-acp-relay-v3.0.1.md)
  show substantial variance and some `-t web` timeouts/no-reply runs, so do
  not treat a single sample as a performance guarantee.
- **Display status mismatch in Hermes core:** `hermes plugins show` can report
  `Status: not enabled` for an implicitly active model provider even though
  `plugins list` says `enabled` and a chat turn works. Tracked by Hermes issue
  #163517; draft fix #163523.
- **Terms:** using an agent through `agy` remains subject to Google's
  Antigravity terms and FAQ. The plugin is not legal advice; read the provider
  terms before use.
