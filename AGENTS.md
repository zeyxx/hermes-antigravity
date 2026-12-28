---
schema: talaria.agents_contract.v1
repo: zeyxx/hermes-antigravity
role: plugin
authority:
  owns:
    - "ACP-only Hermes model-provider plugin (antigravity-acp) across main (upstream-aligned) and fork/talaria (fork-aligned paired with zeyxx/hermes-agent:talaria/dev)"
  ssot_files:
    - "plugin.yaml"
    - "pyproject.toml"
    - "tools/check_acp_only.py"
  non_goals:
    - "Direct-OAuth transport (removed in v3.0.0), Hermes core or Desktop SDK ownership (zeyxx/hermes-agent), profile packages (zeyxx/talaria-profile-distribution), secrets or env reads in plugin code"
upstream_dependencies:
  - repo: NousResearch/hermes-agent
    relation: integrates_with
    pin_rule: "main (SDK migration after v3.0.2) targets vanilla upstream Hermes core (>= 1.1.0); never merge fork-only hooks into main."
  - repo: zeyxx/hermes-agent
    relation: integrates_with
    pin_rule: "fork/talaria pairs with talaria/dev (currently 30df7891e3); cite exact core SHA and never publish fork-vX.Y.Z tags to PyPI."
verification:
  fast: "python3 tools/check_acp_only.py && python3 tools/run_tests.py"
  full: "PYTHONPATH='.:$HOME/.hermes/hermes-agent' python3 tools/run_tests.py && python3 tools/check_acp_only.py && uvx ruff@0.17.7 check . && hermes plugins validate --json --require-sdk ."
  build_host: "local (unit/boundary checks) + VM120 (G0-G4 fork qualification)"
governance:
  risk_tiers: ["R0", "R1", "R2"]
  qualification_boundary: "G0-G4 (VM120 qualification required for fork releases; merged != qualified != deployed != ACL granted)"
  wip_policy: "1 bounded topic = 1 branch = 1 PR; Draft TTL <= 14 days; never auto-amputate O1-O5 dependencies"
  git_identity: "Unified operator/repo Git author + Co-authored-by trailer; never git add -A; never push directly to main"
  escalation_gate: "Maintainer/Human Constituent required for releases, PyPI publication (main only), fork/talaria promotion, and G4 approval"
---

# Agent Notes

This repository is an ACP-only Hermes model-provider plugin (`antigravity-acp`).
The direct-OAuth transport was removed in v3.0.0; do not resurrect it, its
wire client, credential storage, OAuth code, or official-client fingerprint.

## Bi-Branch Model (`FORK.md` on `fork/talaria`)

Two permanent plugin lines are maintained — never cross-contaminate them:

| Variant | Branch | Core target | Release line | PyPI |
| --- | --- | --- | --- | --- |
| Upstream-aligned | `main` | Vanilla `NousResearch/hermes-agent` (`>= 1.1.0`) | `vX.Y.Z` (e.g. `v3.0.2`) | Allowed (maintainer release) |
| Fork-aligned | `fork/talaria` | `zeyxx/hermes-agent:talaria/dev` | `fork-vX.Y.Z` (e.g. `fork-v3.3.0`) | **Never** (Git tags only) |

- Keep `main` clean: upstream-compatible changes only, tested against vanilla upstream core.
- Keep fork-only hooks, qualification artifacts, and paired core tests exclusively on `fork/talaria` (documented in `FORK.md` on that branch).
- UI surfaces live in `zeyxx/hermes-agent` (`apps/desktop` Desktop Plugin SDK first; legacy `web/` dashboard is maintenance-only). Do not maintain a separate web/desktop UI here.

## Layout

- `__init__.py` — publishes the public `antigravity-acp` profile through the
  `hermes_sdk` model-provider factory.
- `acp.py` — `AntigravityACPProfile` on the SDK's built-in ACP client, driving
  the official CLI (`agy acp`). No direct environment reads; launch overrides
  declared in `optional_env` are read through the SDK services.
- `tools/check_acp_only.py` — boundary guard (removed modules absent, no
  `os.environ` reads in root modules, no direct provider registration).
- `tools/run_tests.py` — stdlib test runner.
- `tools/probe_agy_acp.py` — operator-run ACP probe; `--dry-run` launches
  nothing.
- `tools/update_station.py` — stdlib station updater pairing core (`capabilities.json`) and pinned plugin under Hermes's `UpdateLock`; `--dry-run` mutates nothing.

## Environment Variables (`ANTIGRAVITY_ACP_*`) Clarification

- **Plugin code (`__init__.py`, `acp.py`) NEVER reads `os.environ` directly** (enforced by `tools/check_acp_only.py`).
- On `main` (SDK line), `ANTIGRAVITY_ACP_COMMAND` and `ANTIGRAVITY_ACP_ARGS`
  are declared in `plugin.yaml` `optional_env` and read through `hermes_sdk`
  services, never via `os.environ`.
- On `fork/talaria`, runtime settings (`ANTIGRAVITY_ACP_MODE`, `ANTIGRAVITY_ACP_PERMISSION`, `ANTIGRAVITY_ACP_THOUGHT_LEVEL`) are declared in `optional_env` and wired as hook names (`mode_env_var`, `permission_env_var`, `thought_level_env_var`) on the SDK-built client; they are read **by the paired Hermes core**, never via `os.environ` inside plugin modules. Do not break these core hooks or bypass `check_acp_only.py`.

## Gates

```bash
PYTHONPATH=".:$HOME/.hermes/hermes-agent" python3 tools/run_tests.py
python3 tools/check_acp_only.py
uvx ruff@0.17.7 check .
hermes plugins validate --json --require-sdk .
```

- Do not add third-party Python dependencies.
- Code, tests, commits, and docstrings are English; user docs update both
  README languages when user-facing behavior changes.
- Never commit credentials or read secrets/environment variables in plugin code.
- Version changes are maintainer releases (bump `plugin.yaml` and
  `pyproject.toml` in lockstep).

## Phase A Transversal Governance

- **Isolation & Git Identity**: Work in a dedicated worktree under `~/projects/.worktrees/hermes-antigravity/<scope>` from fresh `origin/main` (or `origin/fork/talaria` for fork-only slices). Never edit the primary checkout, never `git add -A`/`.`, never push directly to `main`. Commit under the operator/repo Git identity with trailer `Co-authored-by: <role_id> <<role_id>@agent.local>`.
- **WIP & Draft TTL ≤ 14 days**: 1 bounded topic = 1 branch = 1 PR; Draft PRs expire after 14 days without triage.
- **5-Line Operator Arbitration Header**: Mandatory at the top of ready PRs, handovers, and release/qualification escalations (`1. Objectif & lien`, `2. Fait vérifié`, `3. Écart / Risque`, `4. Décision requise` with `(R)`, `5. Prochain pas`).
- **Non-Amputation of O1–O5 Dependencies**: Never drop or silently close cross-repo dependencies (e.g. `hermes-agent` upstream PRs or VM120 qualification gates) without Human Constituent arbitration.
- **Qualification G0–G4 & 3R (2026-12-23)**: *Merged on `main`/`fork/talaria` ≠ qualified G0–G4 on VM120 ≠ deployed ≠ ACL granted.* Station is client-only (3R).

## Provenance

The ACP integration replaced the direct transport that had been adapted from
`pi-antigravity`; the direct code is intentionally absent. See `LICENSE` and
the archived decision records under `docs/`.
