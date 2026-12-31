# Measurement — `agy 1.6.7` ACP exceptions and native vision `#112` (2026-12-31)

Bounded observations covering two transport exceptions unique to the ACP relay
(`antigravity-acp` / `agy 1.6.7`) relative to HTTP `plugins/model-providers/*`
plugins, plus VM120 qualification results for `zeyxx/hermes-agent#5` (auxiliary
vision) and `zeyxx/hermes-antigravity#112` (native `vision_analyze`).

## Context measured

| Component | Version / SHA |
| --- | --- |
| Plugin candidate (`fork/talaria`) | `9327516859fcbfde861adc2090d1e5ef8e350384` (station install still at `857317c440a98518fcdb65b62705aa0768a31068`) |
| Paired Hermes core (`talaria/dev`) | `30df7891e38428a90dbe47335fbdb431c973c5b6` |
| PR `#5` core candidate (`vision-112-aux`) | `ea7cc593f1ab0558955c935bf84a6077cae457a6` |
| `agent/acp_client.py` SHA-256 | `51c3ebef609fb55a3527002cbb2ad5a5f5c62dacc888a0582808367cf26f3ac7` (identical across installed core, `projects/hermes-agent`, and `vision-112-aux`) |
| Antigravity CLI | `agy` **`1.6.7`** (both station and VM120) |
| Bench | VM120 (`talaria-vm-class1-01`, `/home/ubuntu/hermes-qual/vision-112-167-20261231T140604Z`, `umask 077`, Python `3.14.9`) |

No local or VM120 `core/` or `plugin/` files were patched during probing; all
instrumentation ran in memory. No prompt text, response text, image bytes,
tokens, raw tool arguments, raw call ids, or raw stderr lines were stored.

## Structural difference vs HTTP `model-providers/*` plugins

No other plugin under `plugins/model-providers/` in Hermes core uses ACP (`0`
matches for `use_builtin_acp`, `mcp_bridge`, or `AcpOptions`). External catalog
ACP providers referenced in `agent/copilot_acp_client.py:4`
(`kimchi-acp-provider`, `kiro-acp`, `grok-acp`, `cursor-acp`) were not audited.

| Dimension | HTTP `plugins/model-providers/*` | `antigravity-acp` (`agent/acp_client.py`) |
| --- | --- | --- |
| Payload shape | Structured `messages[]` array | Single flattened text block via `_format_messages_as_prompt` (`agent/acp_client.py:434-488`) |
| Size cap / overflow signal | Provider returns HTTP context-length error; Hermes triggers compaction | Only assistant tool-call `arguments` are capped (`_MAX_TOOL_ARGS_CHARS = 4000`, `:378,397`); no total prompt size cap; `agy 1.6.7` can truncate silently with `<truncated N bytes>` |
| Tool surface | Only the tools declared in the HTTP request exist | `agy 1.6.7` still exposes built-in tools (`list_resources`, `read_resource`, `manage_task`) despite `--agent hermes-bridge` (`tools: []`, `inheritMcp: false`) and `disabledTools` (`acp.py:55-67`) |
| Image input | Standard multimodal content blocks in messages / tool results | Auxiliary vision (`#5`) uses `session/prompt` image blocks (`PASS`). Native `vision_analyze` (`#112`) returns an MCP `tools/call` `image` content block (`FAIL` on `agy 1.6.7`) |

## Exception 1 — Silent prompt truncation (`<truncated 311451 bytes>`)

- **Live symptom:** During a long active Hermes Desktop ACP session, the
  flattened transcript passed to `agy 1.6.7` was replaced partway through by
  `<truncated 311451 bytes>`, hiding the latest operator instruction while
  returning a normal turn with no Hermes-side error or compaction trigger.
- **Origin confirmed:**
  - `0` occurrences of `<truncated ` in this plugin or in core `agent/`.
    `agent/acp_mcp_bridge.py:30,379-381` uses `[truncated N bytes]` (square
    brackets) only on MCP tool text outputs exceeding `_MAX_TOOL_RESULT_TEXT_BYTES`
    (`8 * 1024 * 1024`, 8 MiB).
  - `/home/user/.local/bin/agy` (`1.6.7`) contains `9` occurrences of
    `<truncated `, including `3` occurrences of `<truncated %d bytes>` (first
    offset `154336229`).
- **Impact:** Non-blocking on short turns; **silent blocker** on long sessions
  where the latest instruction or tool result can disappear unnoticed.
- **Measured cutoff and cut rule (P0A, VM120, `agy 1.6.7`, synthetic ASCII prompts):**
  - `SENT_BYTES=399940` (`probe_truncation_limit.py`, `MAX_PROMPTS=1`, `gemini-4-hydrogen`): `STOP_REASON=end_turn`, `STDERR_LINES=0`, `head_exact_match=true`, `tail_exact_match=false`, `truncated_seen_flag=true`, `reported_truncated_bytes=208355` → **`estimated_kept_bytes=191585`** (`reported_last_before_gap=L01916`, `inputTokens=31286`).
  - `SENT_BYTES=199940`: `STOP_REASON=end_turn`, `STDERR_LINES=0`, `head_exact_match=true`, `tail_exact_match=false`, `truncated_seen_flag=true`, `reported_truncated_bytes=8355` → **`estimated_kept_bytes=191585`** (`reported_last_before_gap=L01916`, `inputTokens=31292`).
  - Rule confirmed: `agy 1.6.7` silently keeps the head (`191,585` bytes in both runs) and drops the **tail**, wiping out the latest user instruction at the end of Hermes's flattened transcript.
- **Root-cause fix:** opt-in `AcpOptions.max_prompt_bytes` (`zeyxx/hermes-agent`, branch `fix/acp-prompt-size-guard`) raising `ACPPromptTooLargeError` (classified `FailoverReason.payload_too_large` for byte-scored compaction) before `session/prompt`, set to `150_000` bytes (~21.7% headroom) by `hermes-antigravity` when supported by the core.
- **Workaround on older cores:** Compact the session, open a fresh session, or route very long
  transcripts through an HTTP provider.

## Exception 2 — Unprefixed client tools and native `vision_analyze` (`#112`)

### Offline suite (`93275168` + `ea7cc593`, VM120)

| Command | Result |
| --- | --- |
| `python tools/check_acp_only.py` | `ACP-only boundary OK` |
| `HERMES_CORE=../core python tools/run_tests.py --min-tests 98` | `passed=104 failed=0` |
| `python -m pytest -p no:cacheprovider tests/agent/test_auxiliary_provider_supplied_client.py -q` | `14 passed in 17.56s` |

### Lane A — Auxiliary vision PR `#5` (`agy 1.6.7`, `session/prompt` image block)

Receipt: `results/voie-a-receipt.json` (`hermes-vm120-voie-a/1`, 1 call to
`async_call_llm`, synthetic `900x260` PNG with a random 6-char code only in the
pixels).

- `CALL_RESULT=OK`, `TYPEERROR=false`, **`EXACT_MATCH=true`**,
  `CONTAINS_CODE=true`, `RESPONSE_LEN=6`.
- `RESPONSE_MODEL=gemini-4-neon`, `ELAPSED_S=21.69` (earlier `agy 1.6.1` run:
  `12.65 s`).
- `USAGE`: `prompt_tokens=3348`, `completion_tokens=238`, `total_tokens=3586`.
- `CHILD_ENV_FLAGS`: `dbus_present=true`, `force_file=true`, `ssh_markers=false`.

### Exposed client tools despite `hermes-bridge`

Under `--agent hermes-bridge` (`tools: []`, `inheritMcp: false`), `agy 1.6.7`
still declares `list_resources`, `read_resource`, and `manage_task` (seen in
the active session and present in `/home/user/.local/bin/agy`:
`third_party/jetski/cortex/core/tools/list_resources.go`,
`third_party/jetski/cortex/core/tools/read_resource.go`,
`third_party/oneharness/internal/tools/manage_task.go`). All three names are
already listed in `_ANTIGRAVITY_NATIVE_TOOLS` (`acp.py:60-61`), confirming
`agy 1.6.7` ignores that metadata list.

### Lane C — Native `vision_analyze` with unmodified tripwire (`MAX_PROMPTS=1`)

Summary: `results/voie-c-real-summary.json` (`hermes-vm120-voie-c/1`, selftest
`9/9 PASS`).

- `session/new` succeeded **`3/3`** (`1577.54 ms`, `1368.2 ms`, `1675.86 ms`;
  `models_count=8`, `gemini-4-hydrogen` offered and selected). The
  `2026-12-29` `session_close_called` failure `2.59 s` after `initialize` did
  not reproduce.
- `vision_analyze` executed over the MCP bridge (`NATIVE_VISION_CALLS=1`,
  `AUX_VISION_CALLS=0`, `AUX_CALL_LLM_CALLS=0`) and returned `1` `image/png`
  plus the `166`-char text from `_build_native_vision_tool_result`
  (`is_error=false`).
- After `1` `agent_thought_chunk` (`229` chars) and `0` `agent_message_chunk`
  events, `agy` emitted `tool_call` `list_resources` (`is_ours=false`,
  `status=in_progress`, `dt_ms=18344.87`, `3.22 s` after `vision_analyze`
  returned).
- Hermes's fail-closed foreign-tool tripwire (`agent/acp_client.py:1732-1739`)
  aborted the turn (`stop_reason=cancelled`, `list_resources` emitted
  `completed` `8.42 ms` later at `dt_ms=18353.29`). Two automatic retries were
  blocked by the probe's `MAX_PROMPTS=1` guard (`GUARD_SECOND_PROMPT_BLOCKED`).

### Diagnostic probe — Single `list_resources` bypass (`MAX_PROMPTS=1`)

Summary: `results-listres/listres-112-real-summary.json`
(`hermes-vm120-listres-112/1`, selftest `11/11 PASS`). In-memory bypass allowed
only the first distinct `toolCallId` whose exact name is `list_resources`;
`read_resource`, `manage_task`, any second `list_resources`, and all other
non-bridge tools stayed fail-closed. `ParkedMcpServer._rpc` was wrapped to log
only `{method_class, rpc_error_code, elapsed_ms}`.

| Metric | Observed value |
| --- | --- |
| `session/new` | `OK` (`1896.31 ms`, `models_count=8`, `gemini-4-hydrogen`) |
| `MCP_RPC_COUNTS` | `{"other": 1 (-32601 pre-initialize), "initialize": 1, "tools/list": 1, "tools/call": 1}` |
| `LIST_RESOURCES_SERVER_MATCHES_BRIDGE` | `true` (`rawInput` keys: `["ServerName"]`, `other_key_count=0`) |
| `LIST_RESOURCES_RPC_HIT` | `false` (`resources/list` never reached `ParkedMcpServer._rpc`) |
| `list_resources` duration | `3.17 ms` (`13326.05 -> 13329.22 ms`, `in_progress -> completed`) |
| `OTHER_FOREIGN_TOOL_CLASSES` | `[]` (`FOREIGN_TOOL_REPORTED=0`) |
| `PROMPT_STOP_REASON` | `end_turn` (`RESULT_COMPLETED=true`, `RESULT_FAILED=false`, `ELAPSED_S=12.25`) |
| Chunks `after_image_result_emit` | `1` thought (`247` chars), `0` message |
| Chunks `after_list_resources_bypass` | `2` thought (`595` chars), `8` message (`643` chars) |
| **`EXACT_MATCH` / `CONTAINS_CODE`** | **`false` / `false`** (`VISIBLE_LEN=643`, `REASONING_LEN=842`) |

### Verdict

- **Do not relax `_on_foreign_tool`.** Allowing `list_resources` through stops
  the `cancelled` abort and reveals no other foreign tools, **but native
  `vision_analyze` still fails to return the 6-char code** (`EXACT_MATCH=false`,
  `CONTAINS_CODE=false`, `VISIBLE_LEN=643`). Relaxing the tripwire would widen
  the security surface with no functional gain.
- **MCP `EmbeddedResource` can carry the image, but native `vision_analyze` is not reliable on `agy 1.6.7`.**
  - Binary evidence (`agy 1.6.7`, offset `@157157467`): `agy` exposes
    `(list_resources, read_resource, call_mcp_tool)` for every enabled
    non-browser MCP server, including our own `hermes-tools-*` bridge, despite
    `tools: []`, `inheritMcp: false`, and `disabledTools`.
  - P0C (`probe_default_customizations.py`, `MAX_PROMPTS=1`, VM120):
    `--include-default-customizations=false` produced **zero difference** vs
    default (`MODELS_COUNT=8`, `AVAILABLE_COMMANDS_COUNT=4`, identical reported
    tool list: `["mcp_hermes_probe_srv_hermes_dummy_echo", "list_resources",
    "read_resource", "manage_task"]`). Do not add that flag to `process_args`.
  - `agy 1.6.7` embedded changelog explicitly records: *"Fixed MCP tool results
    containing embedded resources being silently dropped, so text and inline
    media returned by MCP servers now surface in the conversation."*
  - **P0B (`probe_112_embedded_resource.py`, `MAX_PROMPTS=1`, VM120):** converting
    `{"type": "image", ...}` to MCP `EmbeddedResource`
    (`{"type": "resource", "resource": {"uri": "...", "mimeType": "image/png", "blob": data}}`,
    `blob_len=11936`) produced **`EXACT_MATCH=true`**, `CONTAINS_CODE=true`,
    `VISIBLE_LEN=6`, `REASONING_LEN=0`, `ELAPSED_S=9.15`,
    **`LIST_RESOURCES_OBSERVED_EVENTS=0`**, `FOREIGN_TOOL_REPORTED=0`,
    `CANCEL_INTENTS=0`, `NATIVE_VISION_CALLS=1`, `AUX_VISION_CALLS=0`.
  - **Generic core option, not a qualified Antigravity route:**
    `AcpOptions.bridge_image_encoding="embedded_resource"` (`zeyxx/hermes-agent#7`)
    is opt-in. Antigravity does not enable it: the profile sets
    `supports_vision_tool_messages=False` wherever the core exposes the field,
    so `vision_analyze` uses auxiliary vision (`zeyxx/hermes-agent#5`). Direct
    prompt image input has a separate capability check.
  - **Native paired VM120 runs (`agy 1.6.7`, `gemini-4-hydrogen`, strict guard):**
    the earlier `embedded.json` run returned the exact code in `9.40 s` with no
    foreign tool. On the final core assembly `152742e9da` with plugin `b8a1926639`,
    one of four runs returned the exact code. Two were stopped on `list_resources`
    (`2` and `1` foreign-tool events); one completed with a 956-character reply
    that did not contain the code even though no foreign tool was observed. Each
    run emitted one MCP embedded resource, so serialization alone is insufficient.
  - **Auxiliary paired VM120 runs:** core `6e3dbfd79d` (PRs `#5` and `#6`), plugin
    `2cd174677b`, `agy 1.6.7`, three fresh trials with two prompts allowed each.
    All three returned the exact code (17.27 s, 20.45 s, 16.54 s), with one
    auxiliary vision call, zero native vision calls, zero foreign-tool calls, and
    the 150,000-byte prompt cap active. These are isolated samples, not an SLA.
- **`zeyxx/hermes-agent#5` (auxiliary vision) is not blocked by `#112`.** Lane
  A passed on both `agy 1.6.1` and `agy 1.6.7`.

## Explicit unknowns

- Exact wording of the `643`-char visible reply and `842`-char reasoning in the
  diagnostic run (redacted by design — whether `agy 1.6.7` drops or ignores
  `image` blocks in MCP `tools/call` responses is a leading hypothesis, not
  directly quoted).
- Exact method name of the single pre-`initialize` MCP request classified as
  `other` (`-32601`, `dt_ms=7677.32` before `initialize` at `7678.05`).
- Root cause of the `2026-12-29` `session_close_called` race (not reproduced;
  `4/4` `session/new` calls succeeded on `2026-12-31` in `1.37–1.90 s`).
- Exact wording and cause of the 956-character reply in the final paired run
  with zero foreign-tool events. Only length and match flags were retained.
- Whether external catalog ACP providers outside core exhibit either exception.

## Related links

- Auxiliary vision PR: `zeyxx/hermes-agent#5` (`ea7cc593f1ab0558955c935bf84a6077cae457a6`).
- Native vision issue: `zeyxx/hermes-antigravity#112`.
- Earlier baseline: [`2026-12-18-hermes-acp-relay-v3.0.1.md`](2026-12-18-hermes-acp-relay-v3.0.1.md).
- Qualification record: [`../qualification/2026-12-23-vm120.md`](../qualification/2026-12-23-vm120.md).
