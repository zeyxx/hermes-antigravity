# Security Policy

## Reporting a vulnerability

Do not open a public issue for a vulnerability. Use GitHub's private
vulnerability reporting:
<https://github.com/zeyxx/hermes-antigravity/security/advisories/new>

Include the affected version (from `plugin.yaml`) and reproduction steps. A fix
and coordinated disclosure follow the report.

## Secrets

This plugin stores and reads no credentials. It does not read `auth.json`,
credential pools, token files, browser profiles, or `os.environ`. The official
CLI (`agy`) owns its sign-in session.

Never paste OAuth tokens, refresh tokens, or any credential store contents into
issues, PRs, or discussions. Redact logs before sharing them.

## Scope

- In scope: ACP integration (`acp.py`, `__init__.py`), command/argv handling
  delegated to the Hermes core, and enforced absence of direct transport code
  or environment secret reads (`tools/check_acp_only.py`).
- Out of scope: Google-side account enforcement, terms-of-service questions,
  and the CLI's own credential storage (see the disclaimer in the README).
