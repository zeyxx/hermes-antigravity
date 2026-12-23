# Migration v2 → v3

v3.0.0 removed the direct OAuth / Cloud Code Assist transport after account-ban
risk. v3.0.2 keeps the ACP-only provider and fixes duplicate plugin discovery
when the repository is cloned into a Hermes profile. There is no compatibility
mode that restores the removed transport.

## 1. Check prerequisites

- Hermes Agent shipping the public `hermes_sdk` Python SDK (verified against
  upstream `main`; the latest release v1.0.8 does not include it yet).
- The official `agy` CLI installed on the host.
- Python `>= 3.10` for plugin packaging/tests.

## 2. Replace the plugin

Back up your profile configuration, then replace the plugin directory (for
example `~/.hermes/plugins/model-providers/antigravity`) with tag **v3.0.2** or
use your Hermes plugin installer to install/update it.

v3.0.2's `pyproject.toml` deliberately has no `[build-system]` table so Hermes's
plugin manager loads the cloned directory in place rather than installing an
editable package with a second `antigravity` entry point. Keep that omission
when copying or packaging the plugin.

If an older install created an editable package or duplicated plugin row,
verify the installed copy is v3.0.2 and check `hermes plugins list --plain`
before continuing. Do not hand-edit Hermes's managed environments while a
gateway is upgrading them; remove stale editable packages only after a backup.

## 3. Sign in with the official CLI

Run `agy` in a terminal and complete its own sign-in. The plugin never performs
that login and stores no token:

```bash
agy
```

If `agy` works interactively but fails under a systemd user service, verify
that the service runs under the same user and can reach the same keyring
backend. The CLI's own credential storage is outside the plugin's scope.

## 4. Update Hermes configuration

Remove any old direct-transport model/provider configuration you no longer
use, then select the ACP provider:

```bash
hermes config set model.provider antigravity-acp
hermes config set model.default gemini-4-hydrogen
```

Use a base model id (`gemini-4-hydrogen`, `gemini-4-neon`), never a combined id
such as `gemini-4-neon-high`; the CLI reports combined ids as not offered and
falls back. `hermes auth add antigravity-acp` only prints the `agy` sign-in
instruction and creates no credential row.

## 5. Restart and verify

Restart the gateway from a normal shell or service manager (not from inside a
running gateway session), then verify:

- `hermes plugins list --plain` shows one antigravity row at v3.0.2;
- `hermes chat --provider antigravity-acp -m gemini-4-hydrogen -q "Reply with exactly: OK" -Q --format text` returns `OK`;
- the `agy` log shows the model switched to `Gemini 4 Hydrogen (High)`.

`hermes plugins show` may still print `Status: not enabled` on Hermes v1.0.6
while `plugins list` says enabled; this is the upstream display bug #163517,
not a failed installation.

## What changed / what you lose

- No direct HTTP/TLS client, OAuth flow, account registry, or plugin-managed
  credential storage.
- No real-time token streaming or non-zero reported token usage in the relay.
- One `agy acp` process per turn and a large Hermes tool-schema prompt.
- Native `agy` tools that require `session/request_permission` can be answered
  `cancelled` by Hermes core; the default bridged Hermes-tool path avoids this
  but is not a fallback for gated native actions.

See [Compatibility](compatibility.md), [Troubleshooting](troubleshooting.md),
and the [2026-12-18 measurements](measurements/2026-12-18-hermes-acp-relay-v3.0.1.md).
