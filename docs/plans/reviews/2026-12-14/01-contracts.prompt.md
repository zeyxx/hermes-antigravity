You are an ADVERSARIAL REVIEWER. Read-only: do NOT modify any file, do NOT run any command that writes.

Object under review: /home/user/projects/hermes-antigravity-qr/docs/plans/2026-12-14-antigravity-acp-provider.md

Your lens: CONTRACT ACCURACY. Your job is to prove the plan invents or misstates any API of the Hermes core or of the plugin repo. Assume the plan's author was careless: every name, every attribute, every signature must be checked against the real source.

Verify at least these claims (read the real files, cite file:line):
1. `agent.acp_client.ACPClient` exists and is importable; class attributes `default_command`, `default_args`, `command_env_vars`, `args_env_var`, `marker_base_url`, `placeholder_model`, `label`, `missing_command_hint`, `auth_required_hint`, `unsupported_transport_hint`; hooks `model_entry_disabled`, `early_exit_error`; methods `list_models`, `_resolve_command`, `_resolve_args`; constructor kwargs `acp_command`, `acp_args`, `acp_cwd`.
2. `providers.base.ProviderProfile` fields: `process_command`, `process_args`, `process_command_env_vars`, `process_args_env_var`, `login_args`, `static_models`, `supports_model_listing`, `supports_health_check`, `api_mode`, `fallback_models`, `model_aliases`, `auth_type` accepting `"external_process"`.
3. `hermes_cli.auth.resolve_external_process_provider_credentials` behaviour with a missing command (does it raise? which code?).
4. `register_provider` import path used by the plan (`from providers import register_provider`).
5. The claim that `tests/fakes/providers/fake_acp_agent.py` is a usable template for a third-party plugin (does it register a profile the same way the plan says?).
6. The plan's assertion that the repo has "no pytest" and that `tools/run_tests.py` collects plain `test_*` functions — check /home/user/projects/hermes-antigravity-qr/tools/run_tests.py.
7. The plan's claim about `agy acp` from the binary at /home/user/.local/bin/agy (run `agy acp --help` only — read-only).

Core source root: /home/user/.hermes/hermes-agent
Plugin repo root: /home/user/projects/hermes-antigravity-qr

Output format (markdown, max 700 words):
## Verdict
one line: ACCURATE / MINOR DRIFT / MATERIAL ERRORS
## Claim table
| plan claim | verdict (correct/wrong/unverifiable) | evidence file:line | required fix |
## Blocking errors
numbered list, each with the exact wrong text and the exact corrected text
## Notes
anything the plan states that is true but fragile (depends on a private attribute, etc.)
