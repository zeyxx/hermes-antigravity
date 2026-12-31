# Compatibility, capabilities and known limits

## Supported versions

| Component | Requirement / tested values |
|---|---|
| Plugin | `hermes-antigravity` on `fork/talaria` (manifest `3.3.0`: SDK migration + MCP bridge + `/acp` hot switch + `oo7` session keyring; last fork tag `fork-v3.3.0` predates PR #114) |
| Variant | `fork/talaria` paired with `zeyxx/hermes-agent:talaria/dev` @ `30df7891e384` (upstream `v1.1.0` `064c0c9df2` + six fork ACP commits + core MCP bridge + `/acp` runtime override + isolated D-Bus/setup errors); upstream-aligned line is `main` |
| Hermes Agent | `>= 1.1.0`; verified against v1.1.0 `064c0c9df2` shipping `hermes_sdk`; bridge, fork hooks, hot switch and `oo7` D-Bus propagation verified against the paired core `30df7891e384` |
| Python | `>= 3.10` (plugin code); test host ran Python 3.14.9 |
| Antigravity CLI | official `agy` binary on `PATH` (or `ANTIGRAVITY_ACP_COMMAND`); tested with **1.6.7** (auxiliary vision `#5` OK; native `vision_analyze` blocked on `#112` and silent truncation observed), **1.6.3**, **1.6.0**, **1.6.1** and earlier 1.5.x |
| Sign-in | `agy` owns it; run `agy` interactively once on the host. The plugin never performs login. |

Hermes v1.1.0 is the first stable release shipping `hermes_sdk`; the manifest
declares `requires_hermes: ">=1.1.0"`. Do not install this branch on older
releases such as v1.0.8. The normal plugin install remains a directory clone or
the Hermes plugin installer into
`~/.hermes/plugins/model-providers/antigravity`.

## Capability declaration

A working basic turn does not imply parity with another provider. The bridge
declares what it implements, what depends on session options or an opt-in, and
what it does not provide in [`capabilities.json`](../capabilities.json)
(machine-readable: `python3 tools/capabilities.py --json`). Tests keep the
declaration aligned with the profile's registered environment variables, and
`tools/probe_agy_acp.py` records what a given `agy` build advertises.

- **Supported:** live model catalog/selection, usage reporting, idle-session
  reuse, direct streaming calls, the core Parked-MCP tool bridge (or prompt-text
  `<tool_call>` fallback on cores without it), fs bridge, and async-delegation
  event rendering.
- **Conditional:** `ANTIGRAVITY_ACP_MODE` and `ANTIGRAVITY_ACP_THOUGHT_LEVEL`
  apply only when the session advertises the option. Image input is forwarded
  only through the paired core's MCP bridge when the session advertises
  `promptCapabilities.image` and an image-capable model is selected; the
  non-bridge prompt path remains text-only. Native permission requests are
  cancelled in bridge sessions; outside the bridge,
  `ANTIGRAVITY_ACP_PERMISSION=allow-once` selects an offered `allow_once` option
  only (`allow_always` is never selected).
- **Unsupported:** Hermes agent turns keep `acp://` providers non-streaming
  (direct `stream=True` calls do stream); `session/load` / `session/resume`,
  `session/cancel`, the ACP terminal capability and slash commands are not
  provided.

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
- To choose the level explicitly, set `ANTIGRAVITY_ACP_THOUGHT_LEVEL` to one
  the session advertises (`low`, `medium`, `high`, `xhigh`; default: agent
  default). `ANTIGRAVITY_ACP_MODE` selects an advertised session mode
  (`default`, `accept-edits`, `auto`, `plan`); unknown values are ignored.
- **Hot switch:** with the paired core, `/acp mode <id>` and
  `/acp thought <level>` override those environment defaults for the next ACP
  turn in the CLI or gateway chat without a restart; `/acp status` shows the
  active overrides and `/acp reset [mode|thought]` falls back to the
  environment/default. Overrides are profile-scoped and only values the session
  advertises are applied.
- There is no static fallback catalogue in the plugin; the list comes from
  `session/new`.

## Remaining constraints

- **Streaming depends on the caller:** direct `stream=True` calls stream live
  chunks with usage; Hermes's normal agent turn loop keeps `acp://` providers
  non-streaming, so a chat turn arrives as one completion.
- **Native agy tools are locked in bridge mode:** the paired core's Parked-MCP
  bridge stages `hermes-bridge` (`tools: []`, `inheritMcp: false`) and cancels
  native permission requests. Prefer the Hermes tool bridge.
- **Unprefixed client tools under `hermes-bridge` (`agy 1.6.7`, `#112`):**
  `list_resources`, `read_resource`, and `manage_task` remain exposed for any
  enabled non-browser MCP server despite `tools: []`, `inheritMcp: false`,
  `disabledTools`, and `--include-default-customizations=false` (binary
  `@157157467`), and trip the fail-closed foreign-tool guard if invoked.
  Bare MCP `tools/call` `image` blocks have failed native `vision_analyze`.
  MCP `EmbeddedResource` (`AcpOptions.bridge_image_encoding="embedded_resource"`)
  can carry the image, but only one of four final paired VM120 runs returned an
  exact answer; two were stopped by the foreign-tool guard. The plugin does not
  enable this encoding and sets `supports_vision_tool_messages=False` on cores
  that expose the field, routing `vision_analyze` through auxiliary vision
  (`zeyxx/hermes-agent#5`). Direct prompt images remain a separate capability.
  See [2026-12-31 exceptions](measurements/2026-12-31-agy-167-exceptions.md).
- **Silent prompt truncation on long sessions (`agy 1.6.7`):**
  `agent/acp_client.py:_format_messages_as_prompt` sends one flattened text
  block with no total size cap (only assistant tool-call `arguments` are capped
  at 4 000 chars); `agy 1.6.7` silently tail-truncates past **191,585 UTF-8
  bytes** (dropping the latest prompt tail with `stopReason=end_turn`). Cores
  exposing `AcpOptions.max_prompt_bytes` enforce the plugin's `150_000`-byte
  guard and trigger byte-scored compaction before sending. On older cores,
  compact or start a fresh session, or use an HTTP provider for very long
  transcripts.
- **Large prompt / latency:** a turn pays a large serialized tool-schema prompt
  the first time a session is built; see the dated
  [measurements](measurements/2026-12-18-hermes-acp-relay-v3.0.1.md) and treat
  single samples as observations, not an SLA.
- **Display status mismatch in Hermes core:** `hermes plugins show` can report
  `Status: not enabled` for an implicitly active model provider even though
  `plugins list` says `enabled` and a chat turn works. Tracked by Hermes issue
  #163517; draft fix #163523.
- **Terms:** using an agent through `agy` remains subject to Google's
  Antigravity terms and FAQ. The plugin is not legal advice; read the provider
  terms before use.
