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
- Status: clean worktree; `39/39` tests via `python3 tools/run_tests.py`.
- No push, no PR opened. Branch is locally ahead/behind `origin/fork/talaria`; reconcile before pushing.

## Picker fix (done)

- `acp.py`: `discover_models()` returns live IDs from `session/new` (empty on failure); `fetch_models()` returns `[id] ... or None` for Hermes' `/model` and Desktop picker.
- `tests/test_acp_provider.py`: covers `fetch_models` and its wiring into `hermes_cli.models.provider_model_ids`.
- Do not resurrect curated model IDs on failure; the picker must stay empty rather than fake a catalog.

## Blocked / not on active branch

- ACP mode/permission commits: `ac81796` / `67e5e15`, preserved on `backup/acp-mode-permission` at `67e5e15`.
  They add `mode_env_var` / `permission_env_var`; they do not contain the runtime behavior.
- The installed Hermes core (`~/.hermes/hermes-agent`, version `1.0.6`) does not read those variables. The plugin rule 11 forbids `os.environ` / `os.getenv` in plugin modules.
- Therefore mode/permission is blocked on a core change (or an approved supported hook). Do not merge or fake it into the plugin. The active branch stays green without it.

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
git log --oneline -8
git worktree list
```

## Refresh rule

Update this doc whenever a SHA, PR, branch, test count, background job, or pending operator item moves. A stale router is worse than none.