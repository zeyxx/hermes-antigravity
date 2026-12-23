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
- `talaria/dev` qualification on VM120 before a fork release: plugin `64/64`
  against the paired core and core ACP `77` (update the exact gates when they
  change).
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
| Upstream-aligned | `main` | public `NousResearch/hermes-agent` (`>= 0.22.6`, tested against `b15b1618534`) | release line `v3.0.2`; only features that work on a vanilla upstream core |
| Fork-aligned | `fork/talaria` | `zeyxx/hermes-agent:talaria/dev` @ `3a6e1568faf` (upstream `main` `b15b1618534` + six ACP commits) | release line `fork-v3.1.0` (PR #102 merged here) |

`main` stays clean: do not merge fork-only hooks or fork-only feature tests into
it. An upstream-compatible feature goes to `main` through a PR and must pass its
tests against vanilla upstream core. Fork-only work goes to `fork/talaria`, paired
with the core fork line.

## Fork-only increments (`fork/talaria` release `fork-v3.1.0` on top of `main` `v3.0.2`)

- session mode (`ANTIGRAVITY_ACP_MODE`) via the `mode_env_var` core hook.
  Upstream dependency: `NousResearch/hermes-agent#172069`; keep the plugin env
  as a product setting even if the core hook lands.
- opt-in native permissions (`ANTIGRAVITY_ACP_PERMISSION=allow-once`) via the
  `permission_env_var` / `permission_response` core hooks. Upstream dependency:
  `NousResearch/hermes-agent#171942`; `allow_once` only, default `cancelled`,
  never `allow_always`; remove the core hook if upstream provides an equivalent.
- thought-level selection (`ANTIGRAVITY_ACP_THOUGHT_LEVEL`) via the
  `thought_level_env_var` core hook. No upstream PR yet; extract or drop at the
  next upstream sync review.
- prompt rendering of Hermes internal events / tool calls and prompt-result
  usage reporting; live streaming override and idle-session reuse. No upstream
  PR yet; fork-only product need; extract or drop at the next upstream sync
  review.
- `capabilities.json` (this fork variant) and
  `docs/qualification/2026-12-23-vm120.md`. Product-only qualification
  artifacts; never upstream.

Tests on VM120: release candidate against the paired core `talaria/dev`
**64/64**; against vanilla upstream `main` `b15b1618534` **60/64**, the four
failures being the fork-only features above (expected — they are not part of the
upstream-aligned `main` variant). The pre-release tree `be5f84a` measured
62/62 and 58/62 before the release-gate tests were added.

## Paired core line (`zeyxx/hermes-agent:talaria/dev`)

`talaria/dev` is upstream `main` `b15b1618534a3ae6ae334320a86e7e1141fc865e`
plus six commits:

| Core commit | Need | Upstream path / removal condition |
|---|---|---|
| `3a6e1568faf` | Select an advertised `thought_level` config option | No upstream PR yet; fork-only product need; extract or drop at the next upstream sync review |
| `a614c4fcf5f` | Stream session updates live and reuse idle ACP sessions | No upstream PR yet; fork-only product need; extract or drop at the next upstream sync review |
| `4d70a0a750b` | Render events/tool calls in prompts and report prompt usage | No upstream PR yet; fork-only product need; extract or drop at the next upstream sync review |
| `984f0e6db4b` | Opt-in `allow-once` permission policy via env var | Depends on the permission hook; product policy unless upstream adopts an equivalent |
| `04c9aa18433` | Add `permission_response` hook to `ACPClient` | `NousResearch/hermes-agent#171942` open; remove when merged or superseded by a public extension point |
| `a97173d2485` | Let providers apply an advertised session mode | `NousResearch/hermes-agent#172069` open; remove when merged or superseded by a public extension point |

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
