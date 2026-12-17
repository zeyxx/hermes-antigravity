# Contributing to Hermes Antigravity Plugin

Thank you for your interest in contributing to `hermes-antigravity`! This project is an open-source model provider plugin for [Hermes Agent](https://github.com/NousResearch/hermes-agent). Everyone is welcome: human developers and LLM agents alike. The only requirements are the workflow below and respect for the safety rules.

---

## 🛠️ Development Setup

1. **Clone the repository:**
   ```bash
   git clone https://github.com/zeyxx/hermes-antigravity.git
   cd hermes-antigravity
   ```

2. **Set up Python (3.10+). No test framework to install:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```
   The suite runs with the standard library only (`python3 tools/run_tests.py`). There is deliberately **no pytest dependency**: pytest once segfaulted on the maintainer's host and hid the failure, and CI runs on a bare `python3`. Do not add one — a test module that imports pytest cannot even be collected.

3. **Provide the Hermes core** (the plugin imports `providers`, which only exists inside Hermes):
   ```bash
   # option A: use your local Hermes install
   export PYTHONPATH=".:$HOME/.hermes/hermes-agent"
   # option B: clone the core next to the plugin
   git clone --depth 1 https://github.com/NousResearch/hermes-agent.git ../hermes-core
   export PYTHONPATH=".:../hermes-core"
   ```
   Without this, every test module fails to import — and an unimportable module drops its tests **silently**. The runner guards against that (see below).

4. **Install into your local Hermes instance:**
   ```bash
   git clone https://github.com/zeyxx/hermes-antigravity ~/.hermes/plugins/model-providers/antigravity
   ```
   To sync later edits into that install, never `cp` over it (the installed copy is itself a git clone and may hold work that exists nowhere else). Use the guarded sync:
   ```bash
   ./tools/sync-installed.sh --dry-run   # report what would change, write nothing
   ./tools/sync-installed.sh             # sync, refusing if the installed copy has local work
   ```

   Optional: a dev container (`.devcontainer/devcontainer.json`, Python 3.12) gives the same shell; CI does not use it.

---

## 🧪 Testing, Drift & Validation

Before opening a PR, all three must be green:

```bash
# 1. count, then run — the count is the assertion (a module that fails
#    to import drops its tests silently; the number catches that)
python3 tools/run_tests.py --collect-only
python3 tools/run_tests.py --min-tests "$(python3 tools/run_tests.py --collect-only)"

# Profile-attribute tests (tests/test_provider_registration.py) resolve through
# the Hermes provider registry, where the INSTALLED copy
# (~/.hermes/plugins/model-providers/antigravity) shadows this repo. Keep it
# synced (./tools/sync-installed.sh) or the suite asserts against stale code —
# the env-var parity test fails loudly in that case, by design. For a
# real-conditions run without touching anyone's installed copy, shadow the
# repo as the installed plugin in a throwaway home (real loader path, real
# registry layering, zero foreign mutation):
#   mkdir -p /tmp/hreal/plugins/model-providers
#   ln -sfn "$(pwd)" /tmp/hreal/plugins/model-providers/antigravity
#   HERMES_HOME=/tmp/hreal python3 tools/run_tests.py --min-tests \
#     "$(HERMES_HOME=/tmp/hreal python3 tools/run_tests.py --collect-only)"
# Fully hermetic (no installed plugins at all): HERMES_HOME=/tmp/htest (empty dir).

# 2. official CLI fingerprint constants still match models.py (other tracker rows are dated manual measurements)
python3 tools/check_upstream_drift.py

# 3. the plugin still loads as a valid Hermes plugin, with no core overrides
hermes plugins validate --json .   # "ok" must be true
```

If you change anything against the reference (official CLI / live relay), update [`UPSTREAM_DRIFT.md`](UPSTREAM_DRIFT.md) (value + checked date) in the same PR. Never change a value there without changing the code that uses it.

---

## 🤝 Contribution Guidelines

1. **Keep it focused**: only features and fixes related to Google Antigravity / Cloud Code Assist inference and Hermes integration.
2. **Conventional commits, in English**: `fix(auth): …`, `feat(models): …`, `ci: …`, `docs: …`. Code, tests, commits and docstrings are 100% English.
3. **Zero secrets policy**: never commit credentials, tokens, or API keys. The bundled OAuth client id is Google's *public* desktop client (see README § Credential safety), not a secret — but your tokens are. GitHub Push Protection is enabled.
4. **Bilingual user docs**: if you touch user-facing behaviour, update both `README.md` (EN) and `README.fr.md` (FR) in the same PR.
5. **Tests first**: add or update tests in `tests/` covering any behavioural change, and keep the collected count honest (see above).
6. **No new dependencies without discussion**: the plugin ships dependency-free; anything new needs a prior issue.
7. **Version bumps are maintainer releases** (`chore(release)`): do not bump `plugin.yaml` / `pyproject.toml` in a feature PR. The release path is: bump PR (both files in lockstep) → merge → push an annotated tag `vX.Y.Z` → `.github/workflows/release.yml` verifies tag == both version files + suite + drift, then publishes the GitHub release. Never retag or force-push a published tag.
8. **One PR, one change**: wire-protocol realignments land as a single PR, not a drip of renames.

---

## 🧰 Tools

| Script | Role | Gate |
|---|---|---|
| `tools/run_tests.py` | the whole suite (module-level `test_*` functions; hermetic `HERMES_HOME`) | CI `tests` |
| `tools/check_upstream_drift.py` | `CLI_VERSION` / `CLI_BUILD` in `models.py` vs the official constants | CI `drift` |
| `tools/check_release_version.py` | tag == `plugin.yaml` == `pyproject.toml` | release workflow |
| `tools/sync-installed.sh` | guarded sync into the installed plugin (`--dry-run`, refuses on local work) | manual |
| `tools/transport_check.py` | measures the TLS handshake against `transport_contract.json` (permissive/strict) | manual; contract pinned by tests |
| `tools/probe_agy_fingerprint.py` | reads the CLI binary strings for the fingerprint (no network) | manual |
| `tools/probe_agy_acp.py` | ACP probe (`--dry-run` offline; live mode is an operator gesture) | offline mode covered by tests |

## 🔀 Git & merge rules

- `main` is protected: strict `tests` + `drift` checks, linear history, no force pushes, no direct pushes. Everything lands via PR with green CI.
- Squash only. Own PRs cannot be self-approved (GitHub rule): they merge once CI is green. Fork PRs need CI approval first (`gh api -X POST repos/<owner>/<repo>/actions/runs/<id>/approve`), then 1 owner review, then squash-merge when CLEAN.
- Merge authority: the operator's explicit go is the merge decision; the agent executes it.
- Never `git add -A`; stage explicit paths.

## 🚧 Boundaries

- Always: public Hermes surfaces (`ProviderProfile` hooks, `register_provider`). Never: writes into core private tables, runtime rebinding (`sys.modules[...]`, `setattr` on core objects), competing with another plugin's seam.
- Ask first: new dependency, new capability, anything touching credentials, network, releases, or another contributor's scope.
- Unknown is data: report `blocked` or `unknown`; a missing proof is never a pass.

---

## 🤖 Note to LLM Agents

You are welcome to contribute here — but you work for an operator who cannot see what you do not tell them. Before acting, surface each of the following to your operator and wait for an explicit go:

- **Credentials**: any OAuth browser flow, token read/write, or `--force` sync. Never print or commit a secret; report presence, never content.
- **Network & fleet**: any push, PR merge, release, or upstream fetch that mutates shared state.
- **Silent green is not green**: if tests pass but fewer ran than `--collect-only` reports, or an observer/adapter is missing, report `blocked` — never convert a missing proof into success.
- **Unknown stays unknown**: a plugin you cannot load, a core hook you cannot find, a wire value you cannot verify — report it as such. Do not invent it.

The standing rule for this repository: **map the existing before proposing; propose before mutating.** Read the code and the drift tracker first, state what you will change and what proof you will produce, then change it.
