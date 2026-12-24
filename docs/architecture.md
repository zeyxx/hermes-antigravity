# Architecture

`hermes-antigravity` is deliberately thin: it publishes a public
`ProviderProfile` through the Hermes Python SDK (`hermes_sdk`) and delegates
the agent loop to the official Antigravity CLI over the Agent Client Protocol
(ACP).

```text
Hermes chat / CLI / gateway
        │  provider = antigravity-acp
        ▼
Hermes core + hermes_sdk built-in ACP client + ProviderProfile
        │  spawn: agy acp (one process per turn)
        ▼
Official agy CLI  ── owns sign-in, keyring, model catalogue, native tools
        │
        ▼
Google Antigravity service
```

## Boundaries

- **Plugin (`acp.py`, `__init__.py`)**: publishes the `antigravity-acp` profile
  through `hermes_sdk` and supplies its metadata. It imports no Hermes core
  module, implements no OAuth, token storage or HTTP client, and reads no
  environment variable directly.
- **Hermes core / SDK (`hermes_sdk` built-in ACP client, `agent/acp_openai_bridge.py`)**:
  starts `agy acp`, exchanges JSON-RPC messages, serializes Hermes conversation
  and tool schemas into the prompt, parses `<tool_call>` blocks back into Hermes
  tool calls, and executes Hermes tools such as `write_file` and `terminal`.
- **`agy` CLI**: owns login and its own native loop/tools. It advertises the
  live model catalogue through `session/new` and may emit
  `session/request_permission` for its own gated actions.

## Security boundary

- No credentials are stored, read, refreshed, or forwarded by plugin code.
- No module in the plugin reads `os.environ`; the only legacy variable names
  retained are profile `secret_env_vars` used by the SDK's child-environment
  policy for old `ANTIGRAVITY_CLIENT_ID` / `ANTIGRAVITY_CLIENT_SECRET` exports.
- `tools/check_acp_only.py` enforces the boundary: removed direct modules must
  stay absent, no root module may read `os.environ`, and no direct provider
  registration may return.
- Hermes resolves `ANTIGRAVITY_ACP_COMMAND` and `ANTIGRAVITY_ACP_ARGS` at launch;
  the profile's own discovery/setup reads them through the SDK's declared-env
  reader (`optional_env`). The plugin passes no secrets to `agy`.

## Consequences of the seam

The ACP client is a relay, not a native streaming provider: Hermes buffers a
turn, tool/usage updates are not fully propagated, and every turn pays a
process spawn plus a large serialized tool prompt. See
[Compatibility](compatibility.md) and the
[2026-12-18 measurements](measurements/2026-12-18-hermes-acp-relay-v3.0.1.md)
for observed limits and timings.
