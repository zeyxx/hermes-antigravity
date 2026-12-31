# Troubleshooting

## The plugin appears twice in `hermes plugins list`

Check the installed copy's version and `pyproject.toml`:

- v3.0.2 removes the `[build-system]` table that made Hermes PM install an
  editable workspace package beside the directory copy. Replace an older
  installed copy with tag `v3.0.2` (or run your installer update), then check
  `hermes plugins list --plain`.
- Expected single row: `enabled git 3.0.2 antigravity` or
  `enabled user 3.0.2 antigravity` depending on how it was installed.
- If a row from an earlier editable install remains, back up the Hermes
  environment and remove the stale package through the normal package manager
  for that environment; do not edit a running gateway's environment.

## `hermes plugins show` says `Status: not enabled`

Known Hermes core display mismatch (#163517, draft fix #163523): `show` does
not pass the provider's `source`, directory, and category-selected state to
its status helper, unlike `plugins list`. Verify instead:

1. `hermes plugins list --plain` reports the antigravity row as `enabled`.
2. A real turn works with `--provider antigravity-acp` (or the configured
   default).
3. `hermes plugins show` prints `Source: user`/`git` and the expected key
   `model-providers/antigravity`.

Our local VM patch for this display bug was removed before handoff; keep the
upstream issue/PR as the durable fix.

## Model ids fail or switch to the default

`agy acp` accepts base model ids and has a separate `thought_level` option.
Use:

```bash
hermes chat --provider antigravity-acp -m gemini-4-hydrogen -q "Hello"
```

Do not pass `gemini-4-hydrogen-high` or `gemini-4-neon-high`; `agy` warns that
the id is not offered and falls back to the session default. Check the latest
`~/.gemini/antigravity-cli/log/acp-server-*.log` for
`Switching model in session ... to: Gemini 4 ...`.

## `agy` works in a terminal but not under the gateway

The plugin delegates login entirely to `agy`. Run `agy` once as the same Unix
user and verify the keyring/file-storage backend is available to the gateway's
environment. A systemd user unit that lacks a desktop session or SSH
environment may not reach the same keyring. The provider requests the session
bus address through the SDK; `XDG_RUNTIME_DIR` alone is not used to derive it.
Use a nonempty `DBUS_SESSION_BUS_ADDRESS` or leave it unset; older cores can
forward an empty value, whose effect on `agy` is not established. In multiplexed
setups, check the address source for the selected profile. An unlocked keyring
on that bus can be accessed by `agy`. Never copy credential files into the
plugin or paste tokens into an issue.

If the interactive sign-in ran over SSH, `agy` may have written its token to
its file store while a gateway child without SSH markers tries the OS keyring.
Set `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=true` for that profile (the plugin
declares and forwards this opt-in) so `agy acp` reads the same existing file
store. Do not forward SSH variables, copy credential files, or re-authenticate
when the existing session is healthy.

## Gateway does not pick up a config/plugin change

Restart the gateway from a normal shell or service manager. Do not attempt to
restart it from inside the running gateway process; a separate shell avoids
the self-restart guard. After restart, verify `hermes plugins list --plain`,
the model config, and one live turn.

## Turn is slow, has no reply, or `-t web` fails

- Each turn spawns one `agy acp` process and sends the full Hermes tool schema
  prompt; first-run/cold-start overhead can be much larger than warmed turns.
- On 2026-12-18, Hydrogen/Neon text turns were 17–25 s warmed (52 s first run),
  default-tool edit/shell turns varied from 44 to 160 s, and `-t web` runs
  returned no reply, refused, or hit the 170 s cap. Retry once or use a base
  model id; do not treat restricted `-t web` as a native write fallback.
- No real-time streaming and zero reported token usage are known ACP relay
  limits, not plugin errors.

## Native `agy` action fails silently

Hermes core v1.0.6 still answers `session/request_permission` with
`cancelled`. The default bridged path offers Hermes tools and usually avoids
that wall, but a gated native `agy` edit/shell action can fail. Keep the
Hermes tool path available; track the upstream permission issue before relying
on native gated tools.

## Context truncated silently (`<truncated N bytes>`)

Unlike HTTP providers (which return a context-length error and trigger Hermes
compaction), `agent/acp_client.py:_format_messages_as_prompt` flattens the
transcript into one text block without a total size cap. On long sessions,
`agy 1.6.7` silently tail-truncates past **191,585 UTF-8 bytes** (dropping the
latest prompt tail with `<truncated N bytes>` and `stopReason=end_turn`).

- Do not confuse this marker with `[truncated N bytes]` (square brackets),
  which Hermes's MCP bridge emits only on tool text outputs above 8 MiB
  (`agent/acp_mcp_bridge.py:30,379-381`).
- Fix: paired cores exposing `AcpOptions.max_prompt_bytes` enforce the plugin's
  `150_000`-byte cap (`ACPPromptTooLargeError` → byte-scored compaction).
- Workaround on older cores: compact the session, open a fresh session, or
  switch to an HTTP provider for very long transcripts. See
  [2026-12-31 exceptions](measurements/2026-12-31-agy-167-exceptions.md).

## Native vision aborted on `list_resources` (`#112`)

With `agent.image_input_mode: native` on `agy 1.6.7`, `vision_analyze` can fail
after returning `image/png` through the MCP bridge with:

```text
ACP agent tried to execute a native tool outside the Hermes MCP bridge: list_resources (Run list_resources)
```

Even when a diagnostic probe allows that single `list_resources` call through
(it targets `bridge.server_name` and completes in `3.17 ms` without sending
`resources/list` to `ParkedMcpServer._rpc`), bare MCP `image` blocks still fail
(`EXACT_MATCH=false`, `CONTAINS_CODE=false`, `VISIBLE_LEN=643`). Converting the
same PNG payload to an MCP `EmbeddedResource` (`type: "resource"`,
`blob: <base64>`) succeeds in `9.15 s` with `EXACT_MATCH=true` and **`0`**
`list_resources` calls.

- Keep the fail-closed foreign-tool tripwire intact.
- Fix: paired cores exposing `AcpOptions.bridge_image_encoding="embedded_resource"`
  fix native `vision_analyze` end-to-end; on older cores, the plugin sets
  `supports_vision_tool_messages=False` so Hermes falls back to auxiliary
  vision (`zeyxx/hermes-agent#5`, `PASS` on `1.6.1` and `1.6.7`). See
  [2026-12-31 exceptions](measurements/2026-12-31-agy-167-exceptions.md).

## Where to look

- Plugin tests/boundary: `python3 tools/run_tests.py`,
  `python3 tools/check_acp_only.py`.
- Live measurements: [2026-12-18 relay](measurements/2026-12-18-hermes-acp-relay-v3.0.1.md).
- Security reports: [SECURITY.md](../SECURITY.md) — never paste credentials,
  tokens, or raw account logs into public issues.
