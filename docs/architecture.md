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
  through `hermes_sdk` and supplies its metadata. When the core's `AcpOptions`
  exposes `mcp_bridge`, the profile enables it and declares Antigravity's
  native tools for disabling plus `eagerMcpServers` metadata. When the core also
  supports `bridge_workspace_files`, the profile ships a locked custom agent at
  `.agents/agents/hermes-bridge/agent.md` (`tools: []`, `inheritMcp: false`) and
  launches `agy acp --agent hermes-bridge`; older cores get the unchanged
  `AcpOptions()`. It imports no Hermes core module, implements no
  OAuth, token storage or HTTP client, and reads no environment variable
  directly.
- **Hermes core / SDK (`hermes_sdk` built-in ACP client, `agent/acp_openai_bridge.py`,
  `agent/acp_mcp_bridge.py`)**: starts `agy acp` and exchanges JSON-RPC messages.
  In bridge mode it exposes the request's Hermes tools on a per-session loopback
  MCP server, parks each `tools/call` while Hermes executes the tool, and keeps
  the ACP prompt alive across the tool round; native ACP tools and FS requests
  are refused. Without bridge support it falls back to serializing the
  conversation and tool schemas into the prompt and parsing `<tool_call>`
  blocks back into Hermes tool calls.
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
  reader (`optional_env`). The SDK also forwards the declared
  `DBUS_SESSION_BUS_ADDRESS` and the opt-in `AGY_CLI_FORCE_FILE_TOKEN_STORAGE`
  flag to this provider's process when available. The address is not a
  credential, but it can give `agy` access to an unlocked keyring; the flag only
  tells `agy` to use its own existing file-backed token store when the child
  has no SSH session markers. SSH markers (including sockets/agents), other
  providers and credential values are never forwarded by the plugin.

## Consequences of the seam

The ACP client is a relay, not a native streaming provider: Hermes buffers a
turn, tool/usage updates are not fully propagated, and every turn pays a
process spawn plus a large serialized tool prompt. See
[Compatibility](compatibility.md) and the
[2026-12-18 measurements](measurements/2026-12-18-hermes-acp-relay-v3.0.1.md)
for observed limits and timings.
