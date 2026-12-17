# AGENTS.md — hermes-antigravity

Google Antigravity / Cloud Code Assist inference provider for Hermes Agent.
A dependency-free Python `model-provider` plugin: profile in `__init__.py`,
pure translators in `translator.py`/`models.py`, side effects behind explicit
seams in `auth.py`/`client.py`/`accounts.py`, opt-in ACP provider in `acp.py`.

This file is the map. **`CONTRIBUTING.md` is canonical** for the workflow,
the rules and the boundaries — read it before changing anything.

## Commands (canonical)

```bash
export PYTHONPATH=".:$HOME/.hermes/hermes-agent"   # `providers` lives in the Hermes core
python3 tools/run_tests.py --collect-only
python3 tools/run_tests.py --min-tests "$(python3 tools/run_tests.py --collect-only)"
python3 tools/check_upstream_drift.py              # official CLI fingerprint vs models.py constants
hermes plugins validate --json .                   # "ok" must be true
```

No pytest, no third-party test deps — by design. Never add one.

## Structure

- `__init__.py` — provider profiles (`antigravity`, opt-in `antigravity-acp`), auth/refresh seams.
- `auth.py` — Google OAuth PKCE flow, token cache, account registry wiring.
- `accounts.py` — multi-account registry, profile-scoped via `HERMES_HOME`.
- `client.py` — chat-completions transport, quota failover, 403 surfacing, system-prompt placement.
- `acp.py` — opt-in provider over the official `agy acp` CLI (needs core `agent.acp_client`).
- `quota.py` — pure quota core: parsers, formatting, selection rule; zero I/O.
- `models.py` — catalog discovery, model-enum wire labels, core-version gate.
- `translator.py` — pure Hermes ↔ Antigravity payload translation.
- `_qrgen.py` — vendored, byte-identical Nayuki qrcodegen (MIT); never edit or lint it.
- `tests/` — one module per source file plus provider registration; fakes in `tests/fakes/`.
- `tools/` — suite, drift gate, release gate, guarded sync, operator diagnostics.
- `docs/` — decisions, measurements, plans; `docs/archive/` keeps executed plans.
- `UPSTREAM_DRIFT.md` — wire fields and checked dates; only the CLI fingerprint rows are automated.

## Authority (when sources disagree)

1. observed behaviour (run it, read the output)
2. `hermes plugins validate` + the Hermes core on disk (`~/.hermes/hermes-agent`)
3. `UPSTREAM_DRIFT.md` for wire values, `plugin.yaml` for version/floor metadata
4. this file and `CONTRIBUTING.md`
5. prose anywhere else
