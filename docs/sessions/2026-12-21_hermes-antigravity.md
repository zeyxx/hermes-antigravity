# Router — hermes-antigravity 2026-12-21

## Session

- Old/blocked session: `local-8151f4dc52fedcdadc90926ddfdd759363b2e794ab8d96c903b61bda61401731`
  (`hermes-antigravity 15/12`). It compacted/truncated; the plugin was the topic, not the cause.
- Do not use `-c` / `--continue` or `--resume latest` with parallel sessions. Use the explicit ID when resuming.

## Active thread

- Repo: `/home/user/projects/hermes-antigravity`
- Branch: `fork/talaria`
- Base: `3e5b529` (`main`, v3.0.1)
- Local commits:
  - `fb1ff78` — `fix(acp): expose live models to /model and Desktop picker (#99)`
  - `233b2be` — `test(acp): cover picker catalog wiring for external_process profiles (#99)`
  - `a0fcb8f` — `docs: declare the TALARIA development fork line`
  - `f4e9216` — `docs: add session router for 2026-12-21`
  - `7ee0219` — `feat(acp): select an ACP session mode with ANTIGRAVITY_ACP_MODE`
  - `5a3bb12` — `feat(acp): opt into allow_once for native agy permissions`
- Status: clean worktree. `44/44` with `HERMES_CORE=/home/user/projects/.worktrees/hermes-agent/talaria-core-dev`; `42/44` with the installed core (2 mode/permission failures).
- No push, no PR opened. Branch is locally ahead/behind `origin/fork/talaria`; reconcile before pushing. Local history has a redundant `aff3f70` permission commit; final tree is from `5a3bb12`.

## Picker fix (done)

- `acp.py`: `discover_models()` returns live IDs from `session/new` (empty on failure); `fetch_models()` returns `[id] ... or None` for Hermes' `/model` and Desktop picker.
- `tests/test_acp_provider.py`: covers `fetch_models` and its wiring into `hermes_cli.models.provider_model_ids`.
- Do not resurrect curated model IDs on failure; the picker must stay empty rather than fake a catalog.

## Core dev / live gate

- Core dev worktree: `/home/user/projects/.worktrees/hermes-agent/talaria-core-dev`, branch `talaria/dev`, HEAD `ed6e13a`.
  - `3ca0472` — providers can apply an advertised session mode.
  - `25e0c3d` — `permission_response` hook on `ACPClient`.
  - `ed6e13a` — opt-in allow-once permission policy via env var.
- The plugin branch now carries the matching `mode_env_var` / `permission_env_var` attrs and tests. The plugin itself still does not read `os.environ`; the core dev reads the attrs.
- Live core (`~/.hermes/hermes-agent`, 1.0.6) is `main`, not `talaria/dev`, so mode/permission are inactive there. Installing/using core dev is a runtime change and needs operator approval.
- Do not fake plugin-side env reads; the rule 11 guard would fail.

## Old-session block (background)

- `811135`: tool read returned `<truncated 41382 bytes>`.
- `811141`: transcript compacted/truncated at 140 967 bytes; last user message invisible.
- The model lost the active instruction; recovery/`continue` and blocked gateway reload attempts created the loop. Then work drifted to STT/cron.
- The old transcript is lossy. Recover substance via `session_search`/scroll; use git/worktrees as source of truth. Do not try to un-compact.

## Commands

```bash
cd /home/user/projects/hermes-antigravity
git status -sb
python3 tools/run_tests.py
HERMES_CORE=/home/user/projects/.worktrees/hermes-agent/talaria-core-dev python3 tools/run_tests.py
git log --oneline -8
git worktree list
```

## Refresh rule

Update this doc whenever a SHA, PR, branch, test count, background job, or pending operator item moves. A stale router is worse than none.