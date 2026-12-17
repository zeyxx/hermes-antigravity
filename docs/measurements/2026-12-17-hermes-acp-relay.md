# Measurement — Hermes -> `agy acp` relay, end to end (2026-12-17)

Live operator-seated runs through the installed plugin and Hermes CLI, not
the raw probe. Environment: Hermes `v1.0.5+2.gb63cfb5` (upstream core
`111c23a3`), plugin `hermes-antigravity` v3.0.0 (provider
`antigravity-acp`), `agy` 1.5.32 at `~/.local/bin/agy`, signed in to the
operator account.

All runs used a scratch working directory, `--ignore-rules`, `-Q --format
text`, and the advertised model `gemini-4-neon-high`:

```bash
hermes chat --provider antigravity-acp -m gemini-4-neon-high \
  -q "<prompt>" -Q --format text --ignore-rules [extra flags]
```

No credentials were printed or persisted by the plugin. The Hermes session
store recorded each turn; tool-call facts below come from those session
records.

## Results

| Case | Tools exposed | Result | Wall time | Observed path |
|---|---|---|---:|---|
| Text: "Reply with exactly: OK" | default (33 tools) | reply `OK` | 21.87 s | no tool calls |
| Edit in git repo: create `relay-edit.txt` with `OK` | default | file created, content `OK` | 40.84 s | one Hermes `write_file` tool call (emitted by agy through the bridge, executed by Hermes) |
| Shell write in scratch dir: `printf hi > relay-shell.txt` | default | file created, content `hi` | 39.77 s | one Hermes `terminal` tool call, exit 0 |
| Edit in git repo | `-t web` (only web tools) | file created, content `OK` | 40.77 s | zero Hermes tool calls; agy acted with its native tool, no permission request observed |
| Shell write in scratch dir | `-t web` | no file created | 42.09 s | agent refused: no shell/terminal or file-write tool was exposed (only `web_extract`/`web_search`); not a permission `cancelled` |

## What this establishes

- **The Hermes tool bridge works with `agy` on the current core.** Hermes
  serialized its tool schemas into the prompt (`agent/acp_openai_bridge.py`);
  `agy` answered with `<tool_call>` blocks; the core converted them into
  OpenAI `tool_calls`; Hermes executed its own `write_file` / `terminal` and
  the files were verified on disk. The earlier decision ledger row "No
  Hermes tool calling" describes the raw ACP probe with no tools exposed, not
  this path.
- **The default Hermes path avoids the native permission wall.** Because
  Hermes tools are offered, `agy` used the bridged tools and no
  `session/request_permission` reached the core. The hardcoded `cancelled`
  answer in `agent/acp_client.py:566` remains a latent failure only if `agy`
  chooses a native gated tool (or no matching Hermes tool is exposed).
- **Limits remain in the relay itself:** no real-time streaming, ignored
  `usage_update` / `tool_call_update` metadata, zero reported token usage,
  one process per turn, and a large prompt (all default tool schemas): 21.9 s
  for a simple reply versus ~2.6 s median TTFT in the raw ACP probe. A shell
  turn with a restricted toolset was refused by the model rather than
  executed natively.

These measurements do not justify an urgent Hermes-core permission change for
the default bridged path. If core work is considered later, the evidence
points to performance/streaming/telemetry first; a permission callback matters
only for native gated tool calls.
