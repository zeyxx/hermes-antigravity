# Antigravity ACP provider — Implementation Plan (v2, post adversarial review)

> **Status: executed and archived (2026-12-17).** Phase A closed by `docs/decisions/2026-12-16-acp-vs-direct-oauth.md`; Phase B delivered by PR #70 (v1.9.0). Kept for provenance; no longer an active plan.

> This plan records outcomes, proof criteria, dependencies and hard safety gates. Its sequence is a guide; checkboxes track evidence, not permission for external operations.

**Goal:** decide on measured evidence whether the official Antigravity CLI (`agy acp`) can serve as a Hermes provider over the Agent Client Protocol — and only then, if the answer is yes, implement it beside the existing direct-OAuth provider.

**Architecture:** Hermes already ships the client side — `agent.acp_client.ACPClient` is a generic ACP stdio client presented as an OpenAI-shaped client, and `ProviderProfile(auth_type="external_process")` carries the launch spec. The work is measurement first, then a thin `ACPClient` subclass plus a profile wired through `discover_models()` / `setup_status()`. The existing `antigravity` provider keeps its name, behaviour and default status.

**Tech Stack:** Python 3.10+, Hermes core `agent.acp_client` + `providers.base`, `agy` 1.5.30 (`agy acp`), stdio JSON-RPC (ACP).

**Spec:** issue #61. Its text is explicit: *document behaviour, limitations, applicable terms and a possible migration path* **before** deciding whether to implement or replace the current provider. v1 of this plan inverted that order; v2 does not.

## Base state (captured 2026-12-14)

- `origin/main` = `75a5e65` (after #63, #64, #65, #66).
- Planning worktree is **stale**: on `fix/model-lineup-defaults` at `5739b7d`, already merged. Read-only for planning.
- **Prerequisite for any implementation task:** fresh worktree from `origin/main` (`git worktree add ~/projects/hermes-antigravity-acp -b feat/antigravity-acp-provider origin/main`). Never reconcile the stale branch.
- Suite baseline: `tools/run_tests.py` → 210 passed, hermetic `HERMES_HOME`.
- Measured here: `agent/acp_client.py` is **absent** from the core at `v0.21.4` (canary tags) through `v0.22.5`, and **present from `v0.22.6`**. The plugin declares `requires_hermes: ">=0.20.0"` and `MIN_CORE_VERSION = "0.20.0"`.

## Global Constraints

- **No direct relay traffic.** ACP work talks only to `agy`; nothing in this path may call `daily-cloudcode-pa`.
- **Never log or persist credentials.** Reports carry model ids, timings, exit codes and error codes only.
- **The direct-OAuth provider stays untouched and default.** No default-provider switch without the Task 2 decision record and explicit operator sign-off.
- **Offline by default.** Every test runs against a fake ACP agent; the suite stays green without `agy`, without an account, without network.
- **ACP import must be guarded.** `agent.acp_client` does not exist before core `v0.22.6`; an unguarded import would break the OAuth provider on every core from the declared floor up. The ACP profile registers only when the import succeeds.
- **Never reuse the OAuth auth handler.** `_antigravity_auth_add` binds to the `antigravity` pool; `agy` owns its own sign-in.
- **No `--dangerously-skip-permissions`**, in any code path.
- **Bilingual docs.** User-facing changes land in `README.md` and `README.fr.md`.
- **Test harness idiom:** no pytest. `tools/run_tests.py` collects plain module-level `test_*` functions **and** methods on module-local `Test*` classes; no fixtures, no `monkeypatch`. Env is saved/restored inside the test; fakes come from plain helpers.
- **Gates:** `ruff check .` clean, `hermes plugins validate --json .` ok, `tools/check_upstream_drift.py` OK, suite green.

## Review Focus

- `agy` missing or a build without `acp`: actionable failure, never a hang on stdin.
- `agy` present but not signed in: a sign-in hint on the turn, and `hermes auth add antigravity-acp` must not pretend to log in.
- A permission request in an unattended run: the core answers `outcome: cancelled`; assert it and document that `agy`'s own tool use does not happen headless.
- Model catalog: `discover_models()` is the path; a placeholder id must never reach a picker.
- Process lifetime: timeout raises `TimeoutError`; descendants must not survive; `close()` is the cancellation lever.

---

# Phase A — Decide before building (issue #61's actual ask)

## Task 1: Measurement harness (Seat: operator for the live run)

**Files:**
- Create: `tools/probe_agy_acp.py`
- Create: `docs/measurements/2026-MM-DD-agy-acp.md`

**Interfaces:**
- Produces: JSON on stdout — `agy_version`, `argv`, `models[]`, `init_ms`, `ttft_ms`, `turn_s`, `permission_requests`, `auth_error_code`, `stop_reason`, `exit_code`, `stderr_excerpt` (redacted).
- Consumes: `agent.acp_client.ACPClient` when importable, else a minimal inline JSON-RPC writer, so the probe also runs on cores older than `v0.22.6`.
- Seat: **operator**. The probe is the only artifact allowed to run `agy`; an implementer without the seat delivers the script plus dry-run evidence and stops.

- [ ] **Step 1: Dry-run contract** — `python3 tools/probe_agy_acp.py --dry-run` prints the argv (`["agy", "acp"]` unless overridden) and exits 0 **without spawning**.

- [ ] **Step 2: Redaction contract** — every captured value passes through a redactor; a test pushes a marker secret (`sk-MARKER`) through the capture path and asserts it never appears in the report.

- [ ] **Step 3: Operator run** — `python3 tools/probe_agy_acp.py > /tmp/agy-acp.json`; the JSON goes into the PR; no credential exists in it by construction.

- [ ] **Step 4: Record** — fill `docs/measurements/…md` with version, models, timings, permission behaviour, auth error text.

**Decisions this task must close** (recorded, not guessed):
1. Exact argv: is `acp` alone enough (no `--stdio`)?
2. Sign-in: what does `agy` require, and what argv triggers it (feeds `login_args`)?
3. Model ids advertised, and how they compare with the relay catalog from #67.
4. Does it emit `session/request_permission` headless, and what does it do after `cancelled`?

---

## Task 2: Terms, limitations, capability ledger, decision gate

**Files:**
- Create: `docs/decisions/2026-MM-DD-acp-vs-direct-oauth.md`
- Modify: `README.md`, `README.fr.md` (limitations + terms sections only; no claim of support yet)

- [ ] **Step 1: Capability ledger** — one table, direct-OAuth vs ACP, per dimension: Hermes tool calling, system-prompt control, model catalog source, per-turn process cost, latency, failure visibility, terms exposure, account risk. State the **losses** explicitly: under ACP `agy` owns the agent loop, so Hermes tools and system prompt do not apply, and each turn spawns a process.
- [ ] **Step 2: Terms section** — record the applicable Antigravity terms/FAQ constraints at the level of “what a user may and may not do”, without asserting a legal conclusion.
- [ ] **Step 3: Gate checklist** (all true before any Phase B task starts):
  - [ ] Task 1 measurements recorded on a real account, with that account's eligibility stated.
  - [ ] Capability ledger reviewed by the operator.
  - [ ] Terms reading recorded.
  - [ ] Explicit operator sign-off: name, date, scope.
- [ ] **Step 4: Stop point** — Phase A ends here. Phase B is authorised only by that recorded sign-off.

---

# Phase B — Implement only after Phase A sign-off

## Task 3: Provider skeleton with a guarded import

**Files:**
- Create: `acp.py` (client subclass + `antigravity_acp_profile()`)
- Modify: `__init__.py` (register the second profile behind the import guard)
- Create: `tests/fakes/fake_agy_acp.py`, `tests/test_acp_provider.py`
- Modify: `tools/run_tests.py` (`MODULES` entry)

**Interfaces:**
- Consumes: `ACPClient` attributes `default_command`, `default_args`, `command_env_vars`, `args_env_var`, `marker_base_url`, `placeholder_model`, `label`, `missing_command_hint`, `auth_required_hint`; hooks `model_entry_disabled`, `early_exit_error`.
- Produces:
  - `AntigravityACPClient(ACPClient)` — `default_command="agy"`, `default_args=("acp",)`, `command_env_vars=("ANTIGRAVITY_ACP_COMMAND",)`, `args_env_var="ANTIGRAVITY_ACP_ARGS"`, `marker_base_url="acp://antigravity-acp"`, `placeholder_model="acp"`, `label="Antigravity ACP"`, `auth_required_hint` written from Task 1's measured text.
  - `antigravity_acp_profile() -> ProviderProfile` — name `antigravity-acp`, alias `agy-acp`, `auth_type="external_process"`, `api_mode="chat_completions"`, `process_command="agy"`, `process_args=("acp",)`, `supports_health_check=False`, `supports_model_listing=False`, `static_models=()`, `fallback_models=()`, `secret_env_vars=("ANTIGRAVITY_CLIENT_ID", "ANTIGRAVITY_CLIENT_SECRET")`, `create_client(self, **client_kwargs)`.
  - `_fake_agy(*, script=None, advertise=None) -> FakeAgy` with `.path`, `.stop()`, `.received_frames()`, `.last_permission_answer()`, `.child_env()`, `.live_children()`; verbs `_message`, `_result`, `_permission`, `_hang`.

- [ ] **Step 1: Test contract — the guard keeps the OAuth provider alive**

```python
def test_acp_profile_absent_when_core_lacks_acp_client():
    # import acp.py with agent.acp_client blocked in sys.modules
    ...  # assert antigravity (OAuth) still registers, antigravity-acp does not
```

- [ ] **Step 2: RED evidence** — with the guard removed, this test fails with `ModuleNotFoundError`, proving the guard is what is under test.

- [ ] **Step 3: Test contract — kwargs pass through**

```python
def test_create_client_accepts_client_kwargs():
    client = antigravity_acp_profile().create_client(acp_command="/opt/fake/agy", acp_args=["acp"])
    assert client._acp_command == "/opt/fake/agy"
```

- [ ] **Step 4: Green evidence** — suite green; both ids resolve (`antigravity`, `antigravity-acp`); `hermes plugins validate --json .` ok.

**Note:** `plugin.yaml` has no field for “a second provider”; the manifest describes the plugin. Nothing to declare there — a test asserts both ids are registered instead.

---

## Task 4: Model catalog through the real Hermes seam

**Files:**
- Modify: `acp.py` (`discover_models`), `tests/fakes/fake_agy_acp.py`, `tests/test_acp_provider.py`

**Interfaces:**
- Consumes: `ACPClient.list_models(*, timeout_seconds=15.0) -> list[str]`.
- Produces: `AntigravityACPProfile.discover_models(self, **_) -> list[dict]` returning `[{"id": ..., "label": ...}]`.

- [ ] **Step 1: Test contract — the picker seam returns real ids, never the placeholder**

```python
def test_discover_models_returns_acp_ids_without_placeholder():
    fake = _fake_agy(advertise=[{"modelId": "gemini-3.8-flash-tiered"},
                                {"modelId": "claude-opus-5-5-disabled", "_meta": {"disabled": True}}])
    try:
        rows = antigravity_acp_profile().discover_models()
        assert [r["id"] for r in rows] == ["gemini-3.8-flash-tiered"]
        assert "acp" not in {r["id"] for r in rows}
    finally:
        fake.stop()
```

- [ ] **Step 2: RED evidence** — without `discover_models`, the generic path probes HTTP `/models` and returns nothing; the assertion fails on an empty list.

- [ ] **Step 3: Green evidence** — suite green; a second test asserts `static_models == ()` and `fallback_models == ()`, so no curated placeholder can leak into a picker.

---

## Task 5: Turn lifecycle — prompt, timeout, cancel, containment, honest streaming

**Files:**
- Modify: `tests/fakes/fake_agy_acp.py`, `tests/test_acp_provider.py`

**Interfaces:**
- Consumes: `chat.completions.create(model=…, messages=…, timeout=…)`, `client.close()`, `_active_processes`.
- Produces: no new public surface.

- [ ] **Step 1: Test contract — a hung agent raises `TimeoutError` and leaves no child**

```python
def test_hang_raises_timeout_and_reaps_child():
    fake = _fake_agy(script=[_hang()])
    client = AntigravityACPClient(acp_command=fake.path)
    try:
        try:
            client.chat.completions.create(model="gemini-3-flash",
                                           messages=[{"role": "user", "content": "hi"}], timeout=0.5)
        except TimeoutError:
            pass
        else:
            raise AssertionError("expected TimeoutError")
        assert client._active_processes == set()
        assert fake.live_children() == []
    finally:
        fake.stop()
```

- [ ] **Step 2: RED evidence** — an implementation expecting `RuntimeError` fails here: the core raises `TimeoutError`.

- [ ] **Step 3: Test contract — `close()` is the cancellation lever** (there is no `cancel` argument on `create`)

```python
def test_close_interrupts_a_live_session():
    fake = _fake_agy(script=[_hang()])
    client = AntigravityACPClient(acp_command=fake.path)
    ...  # run the turn in a thread, call client.close(), assert the child died and the turn raised
```

- [ ] **Step 4: Documentation contract — streaming is synthesized, not real-time.** `_create_chat_completion` collects the whole prompt, then returns chunk objects. The README limitation section states this; no test may claim user-visible streaming.

- [ ] **Step 5: Green evidence** — suite green; no wall-clock bound anywhere (no `< 3 s`), only ordering, exception types and process state.

---

## Task 6: Auth surface and environment hygiene

**Files:**
- Modify: `acp.py` (`setup_status`, `early_exit_error`), `__init__.py` (env vars), `tests/test_acp_provider.py`

**Interfaces:**
- Produces: `AntigravityACPProfile.setup_status(self, **_) -> dict` shaped `{available, logged_in, detail, login_command}`; `early_exit_error(stderr_text)` mapping `agy`'s sign-in text to a hint.

- [ ] **Step 1: Test contract — the child never receives the plugin's OAuth secrets**

```python
def test_agy_child_env_excludes_plugin_secrets():
    fake = _fake_agy(script=[_result("end_turn")])
    try:
        client = AntigravityACPClient(acp_command=fake.path)
        client.chat.completions.create(model="gemini-3-flash",
                                       messages=[{"role": "user", "content": "hi"}])
        env = fake.child_env()
        assert "ANTIGRAVITY_CLIENT_SECRET" not in env
        assert env.get("ANTIGRAVITY_ACP_PROBE") == "1"   # non-secret vars still pass
    finally:
        fake.stop()
```

- [ ] **Step 2: RED evidence** — the child currently inherits provider credentials; the test fails until `secret_env_vars` is declared (the core strips those names from every spawned subprocess).

- [ ] **Step 3: Test contract — `hermes auth add antigravity-acp` explains itself.** Assert the CLI answers with the `agy` sign-in command rather than a generic “ships no auth_handler” failure, and that no pool row is created for `antigravity-acp`.

- [ ] **Step 4: Green evidence** — suite green; README documents: install `agy`, sign in with `agy`, then select the provider.

---

## Task 7: Docs, drift rows, release note

**Files:**
- Modify: `README.md`, `README.fr.md`, `UPSTREAM_DRIFT.md`

- [ ] **Step 1: README (EN + FR)** — how to enable `antigravity-acp`; install and sign in with `agy`; the three losses (agent loop, system prompt, per-turn process); the permissions reality (unattended turns get `cancelled`, so `agy` tool use does not happen); the terms section written in Task 2.
- [ ] **Step 2: Drift rows** — add `agy acp` availability, measured version, advertised models. **Known limitation:** `tools/check_upstream_drift.py` only compares `CLI_VERSION`/`CLI_BUILD` in `models.py`, so these rows are manual — say so rather than implying automation.
- [ ] **Step 3: Verification** — `ruff check .`, suite green, `hermes plugins validate`, EN/FR section parity; no release bump inside a feature PR (release stays a separate `chore(release)` + annotated tag).

---

## Self-review (v2)

- **Ordering:** #61's “document before deciding” is now Phase A; Phase B sits behind a recorded sign-off.
- **Contract accuracy:** every API named here was checked against the installed core — attributes, hooks, `TimeoutError`, `discover_models`, `setup_status`, `secret_env_vars` stripping, guarded-import floor.
- **Proportion:** no body is transcribed; steps name outcomes plus evidence.
- **Residual unknowns (explicit):** `agy` sign-in argv; whether `agy acp` emits permission requests headless; whether its advertised models match the relay catalog; whether `-32000` is its auth-required code.
- **Out of scope by decision:** making ACP the default; extending the drift checker to ACP rows; any change to the OAuth path.

## Adversarial review log (2026-12-14)

Three independent reviewers (`gpt-6-luna`) audited v1. Corrections forced:

| Finding | Severity | Applied |
|---|---|---|
| Implementation preceded measurement; #61 demands the reverse | blocker | Phase A/B split |
| `list_models()` alone does not feed the picker; `discover_models()` is the seam | blocker | Task 4 |
| `static_models=("acp",)` advertises the placeholder | blocker | `static_models=()` |
| `ACPClient` absent before core `v0.22.6`, plugin floor is 0.20.0 | blocker | guarded import |
| ACP child inherits provider credentials | blocker | `secret_env_vars` + Task 6 test |
| Permission hook invented; core answers `cancelled` | major | Task 6/7 rewritten |
| `create()` raises `TimeoutError`; no cancel arg, `close()` only | major | Task 5 |
| “Streaming” is synthesized after the turn | major | documented limitation |
| `plugin.yaml` has no per-provider field | major | removed from Task 7 |
| `hermes auth add <acp provider>` does not log in | major | Task 6 Step 3 |
| Windows `shlex.split` mangles unquoted paths in the args env var | minor | documented in Task 6 |
| Runner also collects `Test*` methods | minor | Global Constraints |
