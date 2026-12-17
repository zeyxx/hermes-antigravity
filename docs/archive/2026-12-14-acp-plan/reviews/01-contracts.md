## Verdict
MATERIAL ERRORS — most named core APIs exist, but the planned model-picker wiring, placeholder catalog entry, factory signature, permission behavior, and test-runner description need correction.

## Claim table

| plan claim | verdict (correct/wrong/unverifiable) | evidence file:line | required fix |
|---|---|---|---|
| `ACPClient` exists; listed attributes, hooks, methods, and `acp_command`/`acp_args`/`acp_cwd` kwargs [plan:51–55] | correct | `core/agent/acp_client.py:285–355, 516–520`; import in `core/tests/agent/test_acp_client.py:14` | None. |
| Listed `ProviderProfile` fields, including `static_models` and `auth_type="external_process"` [plan:7,54,109] | correct | `core/providers/base.py:175–205, 261–283, 777–784` | None for field names. |
| `create_client()` returns the ACP client [plan:54] | wrong if literal | `core/providers/base.py:559–582`; fake plugin: `core/tests/fakes/providers/fake_acp_agent.py:66–69` | Specify `create_client(self, **client_kwargs)`. Hermes passes kwargs. |
| Missing command in `resolve_external_process_provider_credentials` [plan:80–93] | correct, with distinction | `core/hermes_cli/auth.py:2216–2237`; direct spawn: `core/agent/acp_client.py:428–430` | Resolver raises `AuthError(code="missing_external_process_cli")`; a direct `ACPClient` spawn instead raises `RuntimeError`. |
| `from providers import register_provider`; fake ACP file as plugin template | correct | `core/providers/__init__.py:159–189`; fake: `core/tests/fakes/providers/fake_acp_agent.py:49–75, 133–140`; plugin: `plugin/__init__.py:15, 253` | Registration pattern matches. |
| `ACPClient.list_models()` plus `supports_model_listing=True` supplies the picker [plan:107–109] | wrong | `core/providers/base.py:589–592, 627–642`; `core/hermes_cli/model_setup_flows.py:1028–1039` | Wire `list_models()` through `discover_models()` or an explicit catalog hook. The generic fetch path probes HTTP `/models`. |
| `static_models=("acp",)` while the picker must not advertise the placeholder [plan:36,54,109] | wrong | `core/agent/acp_client.py:305–306, 527–530`; `core/hermes_cli/model_switch_providers.py:1199–1204` | Leave `static_models=()` until real model IDs are measured; keep `"acp"` internal. |
| Repo has no pytest runner/dependency [plan:26] | correct | `plugin/tools/run_tests.py:7–14`; `plugin/pyproject.toml:1–49` | Clarify this means the project uses its custom runner. |
| Runner collects only plain `test_*` functions [plan:26] | wrong | `plugin/tools/run_tests.py:78–100`; `plugin/tests/test_accounts.py:123, 331` | State that it collects module-level functions and methods on module-local `Test*` classes. |
| `agy acp` exists; CLI version is 1.5.30 [plan:9] | unverifiable in part | `/home/user/.local/bin/agy acp --help` exited 0; output shows `Usage: agy acp [flags]` and `--stdio` is default | Subcommand and transport are confirmed; help does not show version 1.5.30. |
| Antigravity returns auth error `-32000` [plan:34] | unverifiable | Core handles `-32000`: `core/agent/acp_client.py:48–49, 333–336`; `agy acp --help` does not establish runtime auth behavior | Keep as a hypothesis until measured. |
| Permission “hook” returns `"deny"`/`"reject"` [plan:183–204] | wrong as written | `core/agent/acp_client.py:547–578` | Core has no public permission hook; it replies with `outcome="cancelled"`. |

## Blocking errors

1. Wrong: `create_client()` returning `AntigravityACPClient`. Correct: `create_client(self, **client_kwargs) -> AntigravityACPClient`.
2. Wrong: `ACPClient.list_models()` plus `supports_model_listing=True` is the catalog path. Correct: explicitly call it through `discover_models()` or another profile catalog hook.
3. Wrong: `static_models=("acp",)`. Correct: `static_models=()` until measured model IDs are available.
4. Wrong: add `_answer_permission(...)` and expect `"deny"`/`"reject"`. Correct: assert the base client’s `cancelled` response, or explicitly override its private handler and pin that wire contract.
5. Wrong: “Tests are plain `test_*` functions.” Correct: include module-level `test_*` functions and `Test*` class methods.

## Notes

`_resolve_command()` and `_resolve_args()` are private methods. Also, `unsupported_transport_hint` is reached by the `--acp` flag probe; `agy acp` uses a subcommand, so that hint path is skipped. Use `early_exit_error()` or another explicit check for a missing `agy acp` subcommand. `agy` help confirms `--agent` and `--app-data-dir` exist; it does not show that either is required.
