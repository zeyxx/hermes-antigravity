# TALARIA fork line (`fork/talaria`)

Two maintained variants of this plugin:

| Variant | Branch | Core it targets | State |
|---|---|---|---|
| Upstream-aligned | `main` | public `NousResearch/hermes-agent` (`>= 0.22.6`, tested against `b15b1618534`) | release line `v3.0.2`; only features that work on a vanilla upstream core |
| Fork-aligned | `fork/talaria` | `zeyxx/hermes-agent:talaria/dev` @ `3a6e1568faf` (upstream `main` `b15b1618534` + six ACP commits) | release line `fork-v3.1.0` (PR #102 merged here) |

`main` stays clean: do not merge fork-only hooks or fork-only feature tests into
it. An upstream-compatible feature goes to `main` through a PR and must pass its
tests against vanilla upstream core. Fork-only work goes to `fork/talaria`, paired
with the core fork line.

## Fork-only increments (`fork/talaria` release `fork-v3.1.0` on top of `main` `v3.0.2`)

- session mode (`ANTIGRAVITY_ACP_MODE`) via the `mode_env_var` core hook.
- opt-in native permissions (`ANTIGRAVITY_ACP_PERMISSION=allow-once`) via the
  `permission_env_var` / `permission_response` core hooks.
- thought-level selection (`ANTIGRAVITY_ACP_THOUGHT_LEVEL`) via the
  `thought_level_env_var` core hook.
- prompt rendering of Hermes internal events / tool calls and prompt-result
  usage reporting; live streaming override and idle-session reuse.
- `capabilities.json` (this fork variant) and
  `docs/qualification/2026-12-23-vm120.md`.

Tests on VM120: release candidate against the paired core `talaria/dev`
**64/64**; against vanilla upstream `main` `b15b1618534` **60/64**, the four
failures being the fork-only features above (expected — they are not part of the
upstream-aligned `main` variant). The pre-release tree `be5f84a` measured
62/62 and 58/62 before the release-gate tests were added.

## Paired core line (`zeyxx/hermes-agent:talaria/dev`)

`talaria/dev` is upstream `main` `b15b1618534a3ae6ae334320a86e7e1141fc865e`
plus six commits:

```
3a6e1568faf feat(acp): select an advertised thought_level config option
a614c4fcf5f feat(acp): stream session updates live and reuse idle ACP sessions
4d70a0a750b fix(acp): render events/tool calls in prompts and report prompt usage
984f0e6db4b feat(acp): allow an opt-in allow-once permission policy via env var
04c9aa18433 feat(acp): add permission_response hook to ACPClient
a97173d2485 feat(acp): let providers apply an advertised session mode
```

`zeyxx/hermes-agent:main` mirrors upstream `main`. Upstream contribution
branches stay based on upstream `main` and carry no fork-only commits:
`feat/acp-session-mode` (`NousResearch/hermes-agent#172069`) and
`feat/acp-permission-hook` (`#171942`). Retire a fork patch once its upstream PR
lands.

Archives: previous core fork line `talaria/dev` @ `ed6e13a9ead` (base `v1.0.6`)
→ tag `archive/core-talaria-dev-20261218`; previous plugin `fork/talaria` tips
→ `archive/fork-talaria-remote-20261223` (`f488e61`) and
`archive/fork-talaria-local-20261223` (`998b766`); PR #102 pre-consolidation
head → `archive/plugin-pr102-8e6b2cf`.

## Maintenance

- Keep the core fork `main` equal to upstream `main` (fast-forward only); rebase
  `talaria/dev` on upstream `main` when updating, then re-qualify on VM120
  (plugin 64/64, core ACP 77).
- Rebase `fork/talaria` onto `main` after every `main` release; update the paired
  core SHA here and in `capabilities.json`.
- Versioning: `main` releases stay plain `vX.Y.Z` (currently `v3.0.2`). Fork
  releases use `fork-vX.Y.Z` tags (`fork-v3.1.0` current), bump `plugin.yaml`
  and `pyproject.toml` in lockstep, pass the fork release workflow against the
  paired core, and never publish to PyPI. Record the paired core commit here and
  in `capabilities.json`.
- No fork feature ever enters an upstream PR branch; upstream PRs are extracted
  one issue at a time and tested against vanilla core.
