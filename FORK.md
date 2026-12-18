# TALARIA development fork (`fork/talaria`)

This branch carries TALARIA's local increments for `hermes-antigravity` while
`main` remains the public, upstream-compatible release line (`v3.0.1`).

## Divergence from main

Based on `main` at `v3.0.1` (`3e5b529`), this line adds two commits:

- `67e5e15` — select an advertised ACP session mode with `ANTIGRAVITY_ACP_MODE`
  (`default`, `accept-edits`, `auto`, `plan`; unset keeps the agent default).
- `ac81796` — opt into native permission responses with
  `ANTIGRAVITY_ACP_PERMISSION=allow-once`: selects the request's offered
  `allow_once` option, never `allow_always`; anything else cancels.

These changes need core ACP hooks that stable Hermes Agent `v1.0.6` does not
ship. The convergence path is upstream Hermes Agent:

- `NousResearch/hermes-agent#172069` — `feat/acp-session-mode`
- `NousResearch/hermes-agent#171942` — `feat/acp-permission-hook`

The two feature tests fail against a vanilla `v1.0.6` core and pass against the
paired core fork line below. Do not deploy this branch on a production host
until that pair is qualified.

## Paired core line

`zeyxx/hermes-agent` branch `talaria/dev` is based on upstream tag `v1.0.6`
(`bfc3c81`) and carries the two upstream hook PRs as a small patch queue:

- `3ca047214fd` — apply an advertised session mode via the `session_mode` hook
  (from #172069, `630ea4efcf`).
- `25e0c3dd03d` — add the `permission_response` hook to `ACPClient`
  (from #171942, `462a50a5e82`).
- `ed6e13a9eadc2d6959e1a59030d944e7027c7800` — allow an opt-in `allow-once`
  permission policy via env var (from #171942, `359805f4f2d`).

The fork keeps `main` aligned with `NousResearch/hermes-agent`'s main; local
patches live only on `talaria/dev` and are retired patch by patch when upstream
merges.

## Maintenance

- Sync from `main` by merge/rebase on each upstream release; keep the two
  feature commits isolated and upstreamable.
- `main` stays clean and compatible with the public core; production remains
  `main` `v3.0.1` + Hermes Agent `v1.0.6` (TALARIA baseline).
- When the hooks land upstream, open PRs from `fork/talaria` to `main`; after
  merge, retire the fork-only commits.
- No fork release has been cut. When one is, bump `plugin.yaml` and
  `pyproject.toml` in lockstep, pass the repository gates, and record the
  paired core commit.
- History: upstream PR #95 (`feat/acp-mode`) was closed while waiting for the
  core hooks; its commits are preserved here.
