# Measurement — Hermes -> `agy acp` relay on v3.0.1 (2026-12-18)

Live operator-seated runs through the installed plugin and Hermes CLI, not the
raw ACP probe. Environment:

- Hermes Agent **v1.0.6** stable (`bfc3c81caa28`, Python 3.14.9)
- plugin `hermes-antigravity` **v3.0.1**, provider `antigravity-acp`
- `agy` **1.6.0** at `~/.local/bin/agy`, signed in to the operator account
- scratch working directory, `--ignore-rules`, `-Q --format text`

All runs used base model ids from the live ACP catalogue: `gemini-4-hydrogen`
(default) or `gemini-4-neon`. `agy` logs confirmed the exact selected models as
`Gemini 4 Hydrogen (High)` / `Gemini 4 Neon (High)`. The old combined ids
(`gemini-4-neon-high`) are not passed.

```bash
hermes chat --provider antigravity-acp -m gemini-4-hydrogen \
  -q "<prompt>" -Q --format text --ignore-rules [ -t web ]
```

Wall time is local wall clock around the CLI command, including process spawn.
Except for the two Hydrogen text runs, these are single samples; provider
latency varied materially during this session, so they are observations, not
an SLA.

## Results

| Case | Model | Tools exposed | Result | Wall time | Observed path / note |
|---|---|---|---:|---:|---|
| Text: `Reply with exactly: OK` | Hydrogen | default | reply `OK` | 51.97 s | first run; cold-start/update overhead included |
| Text: `Reply with exactly: OK` | Hydrogen | default | reply `OK` | 17.21 s | warmed run |
| Text: `Reply with exactly: OK` | Neon | default | reply `OK` | 24.70 s | warmed run |
| Edit in git repo: create `relay-edit.txt` = `OK` | Hydrogen | default | file created, `OK` (2 bytes) | 160.29 s | Hermes write-tool diff output; single sample, high variance |
| Edit in git repo: create `relay-edit.txt` = `OK` | Neon | default | file created, `OK` (2 bytes) | 66.85 s | Hermes write-tool diff output |
| Shell write: `printf hi > relay-shell.txt` | Hydrogen | default | `DONE`, file `hi` (2 bytes) | 44.45 s | Hermes terminal tool path |
| Shell write: `printf hi > relay-shell.txt` | Neon | default | `DONE`, file `hi` (2 bytes) | 81.82 s | Hermes terminal tool path |
| Edit in git repo | Hydrogen | `-t web` | no file; CLI reported no reply after retries | 112.41 s | no reply/retry path |
| Shell write | Hydrogen | `-t web` | no file; CLI reported no reply after retries | 112.16 s | no reply/retry path |
| Edit in git repo | Neon | `-t web` | no file; hit 170 s timeout cap (rc 124) | 172.27 s | no reply |
| Shell write | Neon | `-t web` | refused; no file | 98.32 s | model said only `web_search`/`web_extract` were enabled |

## What this establishes

- **The official CLI relay still works on the current tagged stack.** Hermes
  v1.0.6 + plugin v3.0.1 + `agy` 1.6.0 complete text and bridged tool turns.
- **The Hermes tool bridge works on the default path.** The edit runs show
  Hermes's own write-tool diff/verification output and leave the expected bytes
  on disk; the shell runs leave the shell-written file and reply `DONE`.
- **Latency is variable and higher than the 2026-12-17 baseline samples.** On
  the earlier host/versions (`Hermes v1.0.5+2.gb63cfb5`, `agy` 1.5.32, plugin
  v3.0.0, Neon High), the recorded single runs were 21.87 s for text, 40.84 s
  for edit, and 39.77 s for shell. Today's Neon runs were 24.70 s, 66.85 s,
  and 81.82 s respectively; the Hydrogen edit sample was 160.29 s. These are
  not directly interchangeable benchmarks: the provider, model default, CLI
  version, and load changed. Treat the numbers as a latency warning, not a
  capacity claim.
- **The restricted `-t web` native-tool path was not stable today.** Earlier
  measurements observed a native edit without a permission request; today
  Hydrogen returned no reply on both web-restricted cases and Neon timed out or
  refused. No file was created in any web-restricted case. Do not rely on
  native tools as a fallback for a gated action.
- **The permission and telemetry limits remain in the core.** Static inspection
  of Hermes v1.0.6 still finds the unconditional `cancelled` reply to
  `session/request_permission` in `agent/acp_client.py` (line 566). No
  `usage_update` handling was found there; the no-streaming/zero-usage limits
  documented in the 2026-12-17 measurement still apply and were not re-proven
  by a new timing probe here.

## Fresh-HOME validation (2026-12-18)

Across two fresh-HOME runs that each started with only a depth-1 clone of tag
`v3.0.1` under `plugins/model-providers/antigravity`:

- `hermes plugins list --plain` produced exactly one antigravity row:
  `enabled git 3.0.1 antigravity` (count 1); no
  `hermes_antigravity*.dist-info` / `.egg-info` was present in the first check.
- `hermes plugins show antigravity` still printed `Status: not enabled` — the
  upstream display bug tracked by Hermes issue #163517 (our local patch was
  removed before handoff; draft PR #163523 is still open).
- After `hermes config set model.provider antigravity-acp` and
  `hermes config set model.default gemini-4-hydrogen`, a real chat turn returned
  `PONG_FRESH_310` (74 s wall), and the `agy` log recorded
  `Gemini 4 Hydrogen (High)`.

The temporary HOME and scratch directories were removed after verification.

## Upstream status observed on 2026-12-18

- Hermes issue **#163517** (show/list status mismatch): open.
- Hermes draft PR **#163523** (`plugins show` implicit activation fix):
  open, mergeable, no review/checks.
- Hermes issue **#172256** (loader-derived provider status): open.
- Our duplicate PR **#172447** was closed as duplicate; the `/plugins` delta
  (commit `84471d493f68e64269bd680da64a7da973c4577f` on
  `zeyxx/hermes-agent:fix/plugins-slash-status`) was proposed in a comment on
  #163523.

Previous baseline: [`2026-12-17-hermes-acp-relay.md`](2026-12-17-hermes-acp-relay.md).
Raw ACP probe: [`2026-12-16-agy-acp.md`](2026-12-16-agy-acp.md).
