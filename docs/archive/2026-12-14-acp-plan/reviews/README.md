# Adversarial reviews — ACP provider plan (2026-12-14)

Three independent, read-only reviewers audited [`../plan.md`](../plan.md) (v1) before any code was written. Verdicts cite repository paths from before this 2026-12-17 archive move. Their findings forced v2 (same path), which splits the work into a measurement-and-decision phase before implementation.

## Setup

- **Model:** `gpt-6-luna` via `opencode-go` (one-shot `hermes -z`, tools available, read-only instruction in the prompt).
- **Lenses:** contracts accuracy, failure modes, spec coverage + project fit.
- **Prompt per reviewer:** not retained (`0N-*.prompt.md` files removed 2026-12-17); the verdicts below are the record.

## Verdicts

| File | Lens | Verdict |
|---|---|---|
| `01-contracts.md` | Every core/plugin API named by the plan | MATERIAL ERRORS |
| `02-failure-modes.md` | Hangs, leaks, flaky tests, silent no-ops | FIXABLE GAPS |
| `03-spec-fit.md` | Issue #61 demands and repo conventions | WRONG SHAPE |

## What changed in v2

- Implementation tasks moved behind a written decision gate (issue #61 asks for documentation before deciding to implement).
- Model catalog wired through `ProviderProfile.discover_models()`; `static_models` stays empty so the placeholder never reaches a picker.
- `agent.acp_client` import guarded: the core file is absent before `v0.22.6` while the plugin declares `requires_hermes >=0.20.0`.
- `secret_env_vars` declared so the plugin's OAuth variables are stripped from the `agy` child process.
- Permission behaviour replaced by "assert the core's existing `cancelled` answer"; no invented hook.
- Timeout expectations corrected to `TimeoutError`; `close()` named as the cancellation lever.
- Streaming documented as synthesized after the turn (not real-time).
- `plugin.yaml` provider declaration removed (the manifest has no such field).
- `hermes auth add antigravity-acp` documented as not a login path (`agy` owns its sign-in).
- Test-runner description corrected: module-level `test_*` functions and `Test*` class methods.

## Provenance

The findings are checkable against the sources they name (Hermes core at `/home/user/.hermes/hermes-agent`, this repo at the base commit noted in the plan). The reviewer outputs were captured in the session transcript; `/tmp` copies were cleaned before archival, so the archived text was reconstructed from the stored tool outputs (byte lengths and line counts match the originals).
