# Contributing

This is an ACP-only Hermes model-provider plugin (`antigravity-acp`). The
direct-OAuth path was removed in v3.0.0 after account-ban risk; contributions
must keep it absent.

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
export PYTHONPATH=".:$HOME/.hermes/hermes-agent"
```

The test suite uses the standard library only — no pytest dependency.

## Gates

```bash
python3 tools/run_tests.py
python3 tools/check_acp_only.py
uvx ruff@0.17.7 check .
hermes plugins validate --json --require-sdk .
```

`tools/check_acp_only.py` must stay green: removed direct modules stay absent,
no root plugin module reads `os.environ`, and no direct provider registration
returns.

## Rules

- Code, tests, commits, and docstrings in English; update user docs in both
  `README.md` and `README.fr.md`.
- Zero secrets: never commit credentials. No plugin code may read environment
  secrets; use the public `hermes_sdk` API only (the host resolves process
  command/args; declared values are read via SDK services), no `os.environ`.
- No third-party Python dependencies.
- Keep one PR focused. Never force-push a published tag; releases bump
  `plugin.yaml` and `pyproject.toml` in lockstep.
- Unknown stays unknown: report blockers rather than inventing results.
