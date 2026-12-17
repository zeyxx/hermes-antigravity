> **Status (2026-12-17): superseded by v3.0.0.** The direct-OAuth provider was
> removed because it impersonated Google's official client and led to account
> bans. The plugin is ACP-only; `antigravity-acp` is its sole provider. This
> record is kept for historical measurements and rationale.

> **Update (2026-12-17, live Hermes relay):** with Hermes 1.0.5+2 (core
> `111c23a3`), `agent.acp_openai_bridge` forwards Hermes tool schemas into the
> prompt and parses `<tool_call>` back into Hermes tools. Live
> `hermes chat --provider antigravity-acp` turns executed Hermes `write_file`
> and `terminal` successfully, so the "no Hermes tool calling" rows below
> describe the earlier raw ACP probe path only. The unconditional `cancelled`
> permission answer still applies when `agy` uses a native gated tool instead
> of a bridged Hermes tool. See
> `docs/measurements/2026-12-17-hermes-acp-relay.md`.

# Decision record — ACP vs direct-OAuth for the Antigravity provider

**Status:** ACCEPTED — Phase A validated and signed off on 2026-12-16 by Titouan Corneloup (`@zeyxx`), scope: ACP as an opt-in provider (`antigravity-acp`) beside the direct-OAuth default, which stays unchanged; Phase B implementation authorised.
**Date:** 2026-12-16 · **Author:** hermes (session) · **Issue:** #61
**Inputs:** `docs/measurements/2026-12-16-agy-acp.md` (6 operator-seated runs, `agy` 1.5.30 → 1.5.32),
`docs/archive/2026-12-14-acp-plan/plan.md` (v2), issue #67 (relay catalogue).

## Question

Issue #61: can the official CLI's ACP server (`agy acp`) replace, or sit beside, the plugin's
direct-OAuth transport — and what does Hermes lose if it does?

## Capability ledger (measured unless marked)

| Dimension | direct-OAuth (`antigravity`, current) | ACP (`agy acp`, measured 2026-12-16) |
|---|---|---|
| Transport | HTTPS to the Cloud Code Assist relay, official-client UA fingerprint | Local subprocess over stdio, JSON-RPC (ACP) |
| Auth | Plugin OAuth store (`~/.hermes/antigravity-accounts.json`), pooled | `agy`'s own sign-in (already present; sign-in argv **not measured**) |
| Model catalogue | Relay `fetchAvailableModels`: 20 ids incl. `gemini-3.8-flash-tiered`, `gemini-3-flash`, `gemini-2.5-flash` (#67) | `session/new`: 4 ids (1.5.30) → 20 ids (1.5.32): `gemini-4-neon/carbon/hydrogen-*`, `gemini-pro-orchestrator*`, `claude-opus/sonnet-5-5-*`. Different set, moves with CLI version |
| Hermes tool calling | Yes — Hermes tools and tool loop | **No** — `agy` owns the loop (observed: one `tool_call` + `tool_call_update`, `title: "ls -la"`, `kind: "execute"`, completed) |
| Permission authority | Hermes asks the operator | **Not the operator**: `edit` triggers `session/request_permission`, but Hermes' core answers `cancelled` unconditionally → tool `failed`, no prompt shown. `execute` (`ls -la`) ran to completion with 0 requests. No `fs/*` requests in either run |
| System prompt | Hermes builds it | Prompt forwarded as `session/prompt`; `agy` adds its own instructions (unmeasured) |
| Streaming | SSE deltas in real time | Wire emits `agent_message_chunk`; Hermes' `ACPClient` buffers a turn and returns chunks after it ends |
| Per-turn overhead | HTTP request | Process spawn + `session/new` ≈ 1.0–1.2 s, init ≈ 0.12 s (single samples) |
| Observed latency | not measured here | TTFT 2.2 s (run 1, 1.5.30) · 6.5 s (run 2) · 7.9 s (run 3) — one sample each |
| Failure visibility | HTTP codes; 403 returns HTML indistinguishable from transport error (#67) | JSON-RPC errors (e.g. `-32000` modelled, not yet observed live); `stopReason` present |
| Terms posture | Relies on imitating the official client (documented in the repo); account risk is the known exposure | Uses the official client under its own account; risks tied to `agy`'s own terms |
| Install prerequisite | none beyond the plugin | `agy` installed and signed in |

## What Hermes loses if the default moves to ACP (explicit)

1. **Hermes tools and the Hermes agent loop.** `agy` runs its own tools; Hermes' tool surface
   and permission prompts do not apply. A user who needs Hermes' tools cannot get them via ACP.
2. **The operator's veto over tool actions.** Measured: `edit` requests permission; Hermes'
   `ACPClient` answers `cancelled` unconditionally (`agent/acp_client.py:566`), so the edit
   **fails** with no prompt shown to the operator. Meanwhile an `execute` tool (`ls -la`) ran
   to completion with no request at all. The operator is asked nothing in either case: writes die
   silently, read-shell runs silently.
3. **The relay model catalogue.** ACP advertises a different, version-dependent list; today it
   contains no `gemini-3.8-flash*` / `gemini-3-flash` / `gemini-2.5-flash` ids.
4. **Real-time token streaming as Hermes users experience it** — the core ACP client synthesizes
   chunks after the turn.
5. **Frictionless startup** — each turn pays a spawn plus ≈1 s `session/new`.
6. **One sign-in.** `hermes auth add <acp provider>` is not a login path; `agy` signs in on its own.

What ACP adds: an official, documented integration path (no UA imitation, no relay fingerprint
drift), a live catalogue straight from the CLI, and session metadata (`usage_update`,
`available_commands_update`, `session_info_update`) that the direct path does not provide.

## Terms

Both paths sit under Google's Antigravity terms and FAQ (`https://antigravity.google/terms/`,
`https://antigravity.google/docs/faq/`); ACP is documented at
`https://antigravity.google/docs/ide/extensions/acp`. The direct path imitates the official
client's fingerprint over the relay, which the repository's own README already flags as a
credential/ToS risk. ACP runs the official client as shipped.

An account was suspended after using the direct path (operator report, December 2026).

This record states facts and risks; it is not a legal reading.

## Recommendation

Keep the direct-OAuth provider as the default for now. Add ACP as an **opt-in** provider
(`antigravity-acp`) once Phase B lands, documented with the losses above so nobody enables it
expecting Hermes tools. Revisit the default only after: tool/permission behaviour for
write/shell prompts is measured; the catalogue difference is documented for users; and the
operator records a sign-off.

## Open questions kept explicit

- Are shell commands beyond read-only (`execute`) gated like `edit`, or do they run unasked?
  (An `ls -la` ran unasked; an `edit` requested and failed on Hermes' `cancelled` answer.)
- Sign-in argv for `agy`; behaviour of an unsigned CLI (is it `-32000`?).
- Whether the advertised catalogue depends on `agy` version only, or also account tier / `--agent`.
- Whether `usage_update` tokens match real consumption (for quota display).

## Gate (Phase A → Phase B)

- [x] Measurements recorded for a real account (6 operator-seated runs, `agy` 1.5.30 → 1.5.32).
- [x] Operator reviewed this ledger and the losses list.
- [x] Terms wording confirmed (the account-suspension sentence above).
- [x] Sign-off recorded — Titouan Corneloup (`@zeyxx`), 2026-12-16, scope: ACP as opt-in
      `antigravity-acp` beside the unchanged direct-OAuth default; Phase B authorised.
