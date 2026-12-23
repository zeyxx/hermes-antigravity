# Agent Notes

This repository is an ACP-only Hermes model-provider plugin (`antigravity-acp`).
The direct-OAuth transport was removed in v3.0.0; do not resurrect it, its
wire client, credential storage, OAuth code, or official-client fingerprint.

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

## Gates

```bash
PYTHONPATH=".:$HOME/.hermes/hermes-agent" python3 tools/run_tests.py
python3 tools/check_acp_only.py
uvx ruff@0.17.7 check .
hermes plugins validate --json --require-sdk .
```

- Do not add third-party Python dependencies.
- Code, tests, commits, and docstrings are English; user docs update both
  README languages.
- Never commit credentials or read secrets/environment variables in plugin
  code.
- Version changes are maintainer releases (bump `plugin.yaml` and
  `pyproject.toml` in lockstep).

## Provenance

The ACP integration replaced the direct transport that had been adapted from
`pi-antigravity`; the direct code is intentionally absent. See `LICENSE` and
the archived decision records under `docs/`.
