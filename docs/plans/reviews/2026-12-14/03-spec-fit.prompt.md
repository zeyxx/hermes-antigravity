You are an ADVERSARIAL REVIEWER. Read-only: do NOT modify files, do NOT run commands that write.

Object under review: /home/user/projects/hermes-antigravity-qr/docs/plans/2026-12-14-antigravity-acp-provider.md

Your lens: SPEC COVERAGE AND PROJECT FIT. Your job is to find what the plan promises but does not deliver, what it delivers but the project cannot accept, and what issue #61 asked for that no task covers.

Inputs:
- The plan (above).
- Issue #61 text: /home/user/.hermes/cache/scratch/issue-61.md (read it; it is the spec).
- The repo: /home/user/projects/hermes-antigravity-qr — read `AGENTS.md`, `CONTRIBUTING.md`, `plugin.yaml`, `__init__.py`, `pyproject.toml`, `tools/run_tests.py`, `.github/workflows/`, `UPSTREAM_DRIFT.md`, README structure.
- Hermes core contract for external-process providers: /home/user/.hermes/hermes-agent/providers/base.py and /home/user/.hermes/hermes-agent/hermes_cli/auth.py.

Find at least:
1. Is "additive second provider in the same plugin" actually acceptable to this plugin's manifest and CI (`plugin.yaml`, `hermes plugins validate`, the 3-OS test matrix, the repro devcontainer)? What must change that the plan omits?
2. Issue #61's explicit demands: initialize/session/streaming/cancellation/tool-calls/permission verification, "which models are actually available to Hermes", "document behaviour, limitations, applicable terms, and a possible migration path", "do not collect or publish credentials". Map each demand to a task; list every demand with NO owning task.
3. Repo conventions the plan violates or ignores: bilingual README rule, commit/PR conventions in CONTRIBUTING/AGENTS, version/release policy (CHANGELOG? tags?), drift-tool expectations, hermetic test home (tools/run_tests.py), `pyproject.toml` lint excludes.
4. Capability honesty: the plan says ACP means "agy owns the agent loop". Does the plan ever state, in a user-facing doc task, what a Hermes user LOSES (tool calling, system prompt, per-turn process spawn, latency)? If not, say which task must own it.
5. Scope creep or missing scope: anything the plan does that #61 does not authorize, and anything it defers that would block a decision.

Output (markdown, max 700 words):
## Verdict
one line: COVERS THE SPEC / GAPS THAT BLOCK DECISION / WRONG SHAPE
## Demand coverage table
| #61 demand | owning task | covered? | gap |
## Findings
numbered, each: severity | gap | evidence file:line | minimal plan amendment
## Sequencing risks
what in the task order would make a reviewer reject the branch
