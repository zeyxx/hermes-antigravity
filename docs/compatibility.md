# Compatibility, capabilities and known limits

## Supported versions

| Component | Requirement / tested values |
|---|---|
| Plugin | `hermes-antigravity` v3.1.0 on this `fork/talaria` branch (ACP-only; direct transport removed in v3.0.0); upstream-aligned `main` line is v3.0.2 |
| Variant | `fork/talaria` release `fork-v3.1.0` — paired with `zeyxx/hermes-agent:talaria/dev` @ `3a6e1568faf` (upstream `main` `b15b1618534` + six ACP commits); upstream-aligned line is `main` v3.0.2. See [`FORK.md`](../FORK.md). |
| Hermes Agent | `>= 0.22.6` with the public `agent.acp_client` seam and `agent.acp_openai_bridge` helpers; what the bridge actually does is listed below; live measurements on stable **v1.0.6** |
| Python | `>= 3.10` (plugin code); test host ran Python 3.14.9 |
| Antigravity CLI | official `agy` binary on `PATH` (or `ANTIGRAVITY_ACP_COMMAND`); measured with 1.5.x, 1.6.1 and 1.6.3 — session options are read live and vary by CLI version |
| Sign-in | `agy` owns it; run `agy login` interactively on the host. The plugin never performs login. |

Hermes checks the manifest's `requires_hermes: ">=0.22.6"`. Older cores do not
load this plugin. The normal plugin install remains a directory clone or the
Hermes plugin installer into `~/.hermes/plugins/model-providers/antigravity`.

## Capability declaration

A working basic turn does not imply parity with another provider. The bridge
declares what it implements, what depends on session options or an opt-in, and
what it does not provide in [`capabilities.json`](../capabilities.json)
(machine-readable: `python3 tools/capabilities.py --json`). Tests keep the
declaration aligned with the profile's registered environment variables, and
`tools/probe_agy_acp.py` records what a given `agy` build actually advertises.

| Capability | Status | Notes |
|---|---|---|
| `model_catalog` | supported | Live from session/new: configOptions model option (or legacy models); entries flagged _meta.disabled are filtered; no static fallback catalogue. |
| `model_selection` | supported | session/set_config_option(model) when advertised, else legacy session/set_model; pass base ids only, the level is selected by thought_level. |
| `usage_reporting` | supported | Prompt-result usage is propagated to completion.usage (prompt/completion/total tokens) and in the final streaming chunk. |
| `streaming_direct` | supported | chat.completions.create(stream=True) delegates to the Hermes core streamer when available; emits live chunks and usage. |
| `streaming_agent_turns` | unsupported | Hermes core keeps acp:// providers non-streaming in normal agent turns (agent/turn_api_call.py _should_stream); this plugin cannot opt in. |
| `session_reuse` | supported | The core keeps up to two idle ACP sessions per client (300 s TTL) and reuses one for the next prompt on that client; concurrency starts another session. |
| `session_mode` | conditional | `ANTIGRAVITY_ACP_MODE`. Requires the session advertises a mode config option or legacy modes. Only advertised, enabled mode ids are sent; the current id is skipped; unknown or rejected values are logged and ignored; applied after model selection. |
| `thought_level` | conditional | `ANTIGRAVITY_ACP_THOUGHT_LEVEL`. Requires the session advertises a thought_level config option (low, medium, high, xhigh). Applied after model and mode selection; the current value is not resent and unknown values are logged and ignored. |
| `permission_requests` | conditional | `ANTIGRAVITY_ACP_PERMISSION`. Requires ANTIGRAVITY_ACP_PERMISSION=allow-once and the request offers allow_once. Default is cancelled; allow_always is never selected; there is no interactive human approval prompt inside the ACP bridge. |
| `tool_bridge` | supported | Hermes tool schemas and transcript are rendered into prompt text; <tool_call>{...}</tool_call> JSON blocks become OpenAI function calls. Unparseable <tool_call text is kept and warned. |
| `subagent_delegation_events` | supported | Async delegation completion and failure notices are rendered as Hermes internal events with an authoritative runtime-state block naming delegation ids; the model is told not to claim subagents are still running. |
| `fs_bridge` | supported | initialize advertises fs.readTextFile and fs.writeTextFile; paths are confined to the session cwd, reads of sensitive files are redacted, approval-gated writes are refused. |
| `native_agy_tools` | conditional | `ANTIGRAVITY_ACP_PERMISSION`. Requires the session/request_permission request offers allow_once and ANTIGRAVITY_ACP_PERMISSION=allow-once. With default settings a gated native agy action is cancelled; prefer the Hermes tool bridge. |
| `session_load_resume` | unsupported | The core never sends session/load or session/resume; a turn uses a reused idle session or starts a fresh one. |
| `session_cancel` | unsupported | The core sends no session/cancel; a timeout tears the child session down. |
| `terminal_capability` | unsupported | initialize advertises fs only; no terminal ACP capability or terminal/* handlers exist. |
| `image_input` | unsupported | Prompt rendering keeps text parts only; image and other non-text content is dropped. |
| `slash_commands` | unsupported | The bridge neither advertises nor handles ACP slash commands. |

`schema`: `hermes-antigravity.capabilities/v1`. Status meanings: **supported**
= implemented by this plugin/core seam; **conditional** = only when the session
advertises the option or the operator opts in; **unsupported** = not provided.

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
- There is no static fallback catalogue in the plugin; the list comes from
  `session/new`.

## Remaining constraints

- **Streaming depends on the caller:** direct `stream=True` calls stream live
  chunks with usage; Hermes's normal agent turn loop deliberately keeps
  `acp://` providers non-streaming, so a chat turn still arrives as one
  completion.
- **Permission requests are opt-in:** by default a native `session/request_permission`
  is answered `cancelled`. `ANTIGRAVITY_ACP_PERMISSION=allow-once` selects an
  offered `allow_once` option; `allow_always` is never selected and there is no
  interactive approval prompt in the bridge.
- **Native agy tools are not a parity path:** prefer Hermes tools through the
  text bridge. Gated native actions only work under the opt-in above.
- **Large prompt / latency:** a turn pays a large serialized tool-schema prompt
  the first time a session is built; see the dated
  [measurements](measurements/) and treat single samples as observations, not an SLA.
- **Display status mismatch in Hermes core:** `hermes plugins show` can report
  `Status: not enabled` for an implicitly active model provider even though
  `plugins list` says `enabled` and a chat turn works. Tracked by Hermes issue
  #163517; draft fix #163523.
- **Terms:** using an agent through `agy` remains subject to Google's
  Antigravity terms and FAQ. The plugin is not legal advice; read the provider
  terms before use.
