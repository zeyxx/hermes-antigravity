You are an ADVERSARIAL REVIEWER. Read-only: do NOT modify files, do NOT run commands that write.

Object under review: /home/user/projects/hermes-antigravity-qr/docs/plans/2026-12-14-antigravity-acp-provider.md

Your lens: FAILURE MODES. Your job is to break the plan: find where its implementation would hang, leak a process or a credential, flake in CI, or silently do nothing.

Investigate at minimum (cite file:line from the real sources):
1. Permissions: read /home/user/.hermes/hermes-agent/agent/acp_client.py and report what it ACTUALLY does with an ACP `session/request_permission` from the agent. Does the plan's "deny by default" hook (`_answer_permission`) even have a seam to attach to? If the base client already handles or ignores permissions, the plan's Task 4 is fiction — say so.
2. Hangs: the plan's timeout/cancel test asserts a child dies. Trace `_spawn`, `_terminate_process`, `_release_process` and say whether a hanging agent mid-`session/prompt` actually terminates, and what the real timeout parameter name is (`timeout=0.5` in `chat.completions.create` — is it honoured?).
3. Placeholder model: the plan asserts the placeholder is never sent as a model selection. Verify against `_session`, `_model_selection_request`, `placeholder_model` semantics. Is the claim provable by a test the plan sketches?
4. Credentials: any path where the plugin's ACP path could read the OAuth registry (`auth.py`, `~/.hermes/antigravity-accounts.json`) or log a token. Name the exact function boundaries.
5. Test flakiness: the plan asserts wall-clock bounds (`< 3 s`), uses a fake process and `live_children()`. Which of those will flake on a loaded Windows CI runner, and what is the deterministic replacement?
6. Env overrides: `ANTIGRAVITY_ACP_COMMAND`/`_ARGS` — collision risk with the existing plugin's env vars and with `hermes auth` for an `external_process` provider (read `hermes_cli/auth.py::resolve_external_process_provider_credentials` and `agent/credential_pool_plugin.py::external_process_login`). What happens on `hermes auth add antigravity-acp`?
7. Windows: any argv/path assumption that breaks (binary `agy` vs `agy.exe`, `shlex.split` on Windows paths).

Core root: /home/user/.hermes/hermes-agent
Plugin repo: /home/user/projects/hermes-antigravity-qr

Output (markdown, max 700 words):
## Verdict
one line: SOUND / FIXABLE GAPS / FUNDAMENTALLY WRONG
## Findings
numbered, each: severity (blocker/major/minor) | what breaks | evidence file:line | concrete fix
## What the plan gets right
short list, so the author knows what not to churn
