# TALARIA product fork

`zeyxx/hermes-agent` is the single downstream product fork for the sovereign
cognitive OS. The product is one logical tree:

- `zeyxx/hermes-agent` — core, CLI, desktop app (`apps/desktop`, including
  the Desktop Plugin SDK), legacy web dashboard (`web/`, maintenance only),
  and future surfaces such as mobile.
- `zeyxx/hermes-antigravity` — the Hermes plugin artifact. It stays a separate
  repository because Hermes plugin packaging, publication, and catalog entries
  require it; `fork/talaria` is its fork-aligned line, pinned by the core fork.

No separate web UI, desktop application, or TALARIA runtime is maintained
alongside the fork. TALARIA remains the design/contracts/qualification repo;
runtime code lives in the Hermes fork or its pinned plugin artifact.

## Branch model

| Repository | Branch | Lifetime | Rule |
|---|---|---|---|
| `zeyxx/hermes-agent` | `main` | permanent | Fast-forward mirror of `NousResearch/hermes-agent:main`; no fork-only commits |
| `zeyxx/hermes-agent` | `talaria/dev` | permanent | The single product integration/qualification branch; all qualified needs together; paired with `zeyxx/hermes-antigravity:fork/talaria`; tags `fork-vX.Y.Z`; never published to PyPI |
| `zeyxx/hermes-agent` | `talaria/<need>` | short-lived | One fork-only need or qualification slice, based on `talaria/dev`; merged only after its checks; delete after merge |
| `zeyxx/hermes-agent` | `feat/<topic>` | short-lived | Upstream candidate based on `upstream/main` with no fork-only commits; PR to NousResearch; retire the fork patch when merged |
| `zeyxx/hermes-antigravity` | `main` | permanent | Upstream-aligned publishable plugin line (PyPI/catalog candidates) |
| `zeyxx/hermes-antigravity` | `fork/talaria` | permanent | Fork-aligned plugin line paired with core `talaria/dev`; fork tags only; never published to PyPI |

Feature branches are **per need**, not per permanent surface. The surfaces live
in one repository and are separated by their paths (`web/`, `apps/desktop`,
future `apps/mobile`); no permanent `desktop`, `web`, or `mobile` branches.

Desktop UI work targets the existing Hermes Desktop surface (`apps/desktop`)
through the public Desktop Plugin SDK first; the SDK also covers the gateway
Webapp in a browser. The legacy standalone web dashboard (`hermes dashboard`,
`web/`) is deprecated upstream: do not add features there; touch it only for
transitional maintenance with a linked removal condition. Any standalone web UI
prototype is frozen; its requirements are ported incrementally into the Hermes
surfaces rather than kept as a third application.

## Extension rules

- Upstream first: implement through public Hermes extension points (plugins,
  SDK, hooks) before touching core.
- Every fork-only change is listed in this file (or its linked ledger) with
  its reason, upstream PR/issue when one exists, and removal condition.
- No fork-only commit enters an upstream PR branch; extract each upstreamable
  change from `upstream/main` one issue at a time.
- Retire a fork patch as soon as upstream ships an equivalent. Prefer deleting
  local code over maintaining a hook forever.
- Keep fork-only core diff small and path-isolated; do not fold product refactors
  into the fork core.
- `talaria/dev` qualification on VM120 before a fork release: plugin suite green
  against the paired core and core ACP tests green (update the exact gates when
  they change).
- Fork-only releases are tags only (`fork-vX.Y.Z`), never PyPI. Upstream-aligned
  releases from plugin `main` remain `vX.Y.Z`.
- The fork product pins its plugin line; no duplicate copy of the plugin inside
  the core tree. If a future surface (mobile) is open-sourced by Hermes, bring
  it into the fork at its upstream path or pin it only when its packaging
  requires a separate repository.

## Exit / extraction guarantee

All product-only changes live in `talaria/dev` and the paired plugin line
`fork/talaria`; `main` remains an upstream mirror and the ledger above names
every intentional divergence. If the upstream relationship breaks or Hermes
changes direction, freeze upstream and continue from `talaria/dev` plus the
pinned plugin tag. There is no third runtime application to extract or
reconstruct.

## Plugin fork line (`fork/talaria`)

Two maintained variants of this plugin:

| Variant | Branch | Core it targets | State |
|---|---|---|---|
| Upstream-aligned | `main` | public `NousResearch/hermes-agent` (`>= 1.1.0`, tested against `v1.1.0` `064c0c9df2`) | release line `v3.0.2` predates the SDK migration; branch carries only upstream-compatible changes |
| Fork-aligned | `fork/talaria` | `zeyxx/hermes-agent:talaria/dev` @ `30df7891e3` (upstream `v1.1.0` `064c0c9df2` + six ACP commits + core MCP bridge + `/acp` runtime override + isolated D-Bus/setup errors) | manifest `3.3.0` carries SDK migration + MCP bridge + fork hooks + `/acp` hot switch + `oo7` session keyring propagation; last tag `fork-v3.3.0` predates PR #114 |

`main` stays clean: do not merge fork-only hooks or fork-only feature tests into
it. An upstream-compatible feature goes to `main` through a PR and must pass its
tests against vanilla upstream core. Fork-only work goes to `fork/talaria`, paired
with the core fork line.

## Fork-only increments (`fork/talaria` after the SDK migration on top of `main`)

- SDK-compatible preservation of the fork hooks: the profile decorates the
  SDK-built ACP client with `mode_env_var`, `thought_level_env_var` and
  `permission_env_var` for the paired core hooks, and layers the event-aware
  prompt renderer over the SDK client without importing Hermes core modules.
- Core MCP bridge enabled when `AcpOptions` exposes `mcp_bridge`,
  `session_meta` and `bridge_workspace_files`: Hermes tools travel over the
  loopback Parked-MCP server and the core stages the locked `hermes-bridge`
  custom agent (`tools: []`, `inheritMcp: false`) selected with `--agent`.
  Older cores fall back to the prompt-text `<tool_call>` bridge.
- `capabilities.json` (this fork variant) and
  `docs/qualification/2026-12-23-vm120.md`. Product-only qualification
  artifacts; never upstream.
- ACP hot switch through the paired core: the plugin calls
  `ACPClient.enable_runtime_overrides()` when the core offers it (feature
  detection), and the core's `/acp status|mode|thought|reset` command changes
  profile-scoped overrides for the next turn without editing gateway env vars or
  restarting. Overrides win over `ANTIGRAVITY_ACP_MODE` /
  `ANTIGRAVITY_ACP_THOUGHT_LEVEL`; `reset` falls back to the env/default.

The fork-only hook features remain the same product settings as `fork-v3.1.0`:
session mode (`ANTIGRAVITY_ACP_MODE`) via the `mode_env_var` core hook
(`NousResearch/hermes-agent#172069`), opt-in native permissions
(`ANTIGRAVITY_ACP_PERMISSION=allow-once`) via `permission_env_var` /
`permission_response` (`NousResearch/hermes-agent#171942`; never
`allow_always`), thought-level selection (`ANTIGRAVITY_ACP_THOUGHT_LEVEL`) via
`thought_level_env_var`, event-aware prompt rendering/prompt-result usage, live
streaming and idle-session reuse. Retire a core hook when upstream provides an
equivalent.

## Paired core line (`zeyxx/hermes-agent:talaria/dev`)

`talaria/dev` is upstream `v1.1.0`
`064c0c9df2d1df27a813b5978bcd11fd757dcb2d` plus six ACP commits, the core MCP
bridge and the `/acp` runtime override:

| Core commit | Need | Upstream path / removal condition |
|---|---|---|
| `87eddd483d` | Select an advertised `thought_level` config option | No upstream PR yet; extract or drop at the next upstream sync review |
| `ff2cdd0bf3` | Stream session updates live and reuse idle ACP sessions | No upstream PR yet; extract or drop at the next upstream sync review |
| `d434daac44` | Render events/tool calls in prompts and report prompt usage | No upstream PR yet; extract or drop at the next upstream sync review |
| `a9c6870d45` | Opt-in `allow-once` permission policy via env var | Depends on the permission hook; product policy unless upstream adopts an equivalent |
| `2937d475ca` | Add `permission_response` hook to `ACPClient` | `NousResearch/hermes-agent#171942` open; remove when merged or superseded by a public extension point |
| `6804805e5c` | Let providers apply an advertised session mode | `NousResearch/hermes-agent#172069` open; remove when merged or superseded by a public extension point |
| `fd98af45d2` | Add loopback MCP bridge for ACP sessions | Fork product need until upstream ships an equivalent |
| `b17482ef5e` | Stage provider bridge files in the ACP workspace | Paired with the locked `hermes-bridge` agent; remove with the bridge |
| `def31d7bcb` | Merge PR #2 into `talaria/dev` | Integration merge commit |
| `8562118de4` | Add `/acp` runtime override store and command for hot-switching session mode/thought level | Fork product need until upstream ships an equivalent; remove when superseded |
| `24fa208aee` | Merge PR #3 into `talaria/dev` | Integration merge commit |
| `8896757e17` | Preserve scoped provider setup errors and opt-in `acp_keep_env` bus isolation (`DBUS_SESSION_BUS_ADDRESS`) | Fork product need until upstream exposes `acp_keep_env` and scoped setup errors; remove when superseded |
| `30df7891e3` | Merge PR #4 into `talaria/dev` | Integration merge commit |

### Qualification on VM120 (2026-12-27, session keyring D-Bus propagation)

- Paired core `30df7891e3` (feature commit `8896757e17`): plugin **81/81**,
  `tools/check_acp_only.py` OK, `hermes plugins validate --json --require-sdk`
  OK (16 checks).
- Paired core targeted suites **137 passed** (recorded on `zeyxx/hermes-agent#4`).

### Qualification on VM120 (2026-12-25, ACP hot switch)

- Paired core `24fa208aee` (feature commit `8562118de4`): plugin **66/66**
  (including the feature-detection hook test), `tools/check_acp_only.py` OK,
  `hermes plugins validate --json --require-sdk` OK (16 checks).
- Paired core targeted suites **81 passed**
  (`test_acp_command.py`, `test_acp_client.py`, `test_commands.py`,
  `test_slash_exec_verdicts.py`, `test_gateway_command_parity.py`,
  `test_desktop_slash_registry.py`, `test_docs_drift.py`).
- Core `scripts/check --base fork/talaria/dev --changed`: 21 checks ok;
  `scripts/run_tests.sh` on changed test files: 81 passed.

### Qualification on VM120 (2026-12-24, branch repair)

- Paired core `def31d7bcbd0`: plugin **65/65**,
  `tools/check_acp_only.py` OK, `hermes plugins validate --json --require-sdk`
  OK (16 checks).
- Vanilla upstream `v1.1.0`: fork line **60/65** (the five failures are the
  fork-only hooks absent from upstream); upstream-aligned `main` cleanup
  **39/39** and validate OK (16 checks).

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
  (plugin suite green against the paired core, core ACP tests green).
- Rebase `fork/talaria` onto `main` after every `main` release; update the paired
  core SHA here and in `capabilities.json`.
- Versioning: `main` releases stay plain `vX.Y.Z` (currently `v3.0.2`). Fork
  releases use `fork-vX.Y.Z` tags (manifest `3.3.0`; last tag `fork-v3.3.0`),
  bump `plugin.yaml`
  and `pyproject.toml` in lockstep, pass the fork release workflow against the
  paired core, and never publish to PyPI. Record the paired core commit here and
  in `capabilities.json`.
- No fork feature ever enters an upstream PR branch; upstream PRs are extracted
  one issue at a time and tested against vanilla core.
