# Security Policy

## Reporting a vulnerability

Do not open a public issue for a vulnerability. Use GitHub's private
vulnerability reporting:
<https://github.com/zeyxx/hermes-antigravity/security/advisories/new>

Include the affected version (from `plugin.yaml`) and reproduction steps. A fix
and coordinated disclosure follow the report.

## Secrets

Never paste OAuth tokens, refresh tokens, or the contents of
`~/.hermes/auth.json` or any legacy `antigravity-accounts.json` into issues, PRs
or discussions. Redact harnesses and logs before sharing them.

## Scope

- In scope: credential handling (`auth.py`, `accounts.py`), token storage and
  sync paths, request construction/redaction, the vendored `_qrgen.py`.
- Out of scope: Google-side account enforcement and terms-of-service questions
  (see the disclaimer in the README).
