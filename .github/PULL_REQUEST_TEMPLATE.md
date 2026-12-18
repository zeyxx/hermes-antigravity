## What

<!-- Summary of the change. -->

## Why

<!-- The problem being solved; link an issue or measurement when useful. -->

## Boundary checks

- [ ] ACP-only boundary preserved: no direct OAuth/token storage or environment-secret reads in plugin modules.
- [ ] No credentials, private account data, or raw logs in this PR.
- [ ] User docs updated in both `README.md` and `README.fr.md` when behavior changes.

## Verification

<!-- Commands/gates run and observed results; redact secrets from logs. -->

- [ ] `python3 tools/run_tests.py`
- [ ] `python3 tools/check_acp_only.py`
- [ ] `uvx ruff@0.17.7 check .`
- [ ] `hermes plugins validate --json .`
- [ ] Any additional live measurement attached or linked.
