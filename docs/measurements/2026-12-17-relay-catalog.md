# Relay catalog and `gemini-3.8-flash` routing — measured 2026-12-17

Operator-seated run of the scratch probe (read-only: one `fetchAvailableModels`
call, four small `streamGenerateContent` probes) on the account after the stale
test account in the registry was removed and the real one reactivated. No token
or account identifier is recorded here.

## `fetchAvailableModels` — 20 ids

| id | `info.model` |
|---|---|
| `claude-opus-5-5-disabled` | `MODEL_PLACEHOLDER_M538` |
| `claude-sonnet-5-5-disabled` | `MODEL_PLACEHOLDER_M539` |
| `gemini-2.5-flash` | `MODEL_GOOGLE_GEMINI_2_5_FLASH` |
| `gemini-2.5-flash-lite` | `MODEL_GOOGLE_GEMINI_2_5_FLASH_LITE` |
| `gemini-2.5-flash-thinking` | `MODEL_GOOGLE_GEMINI_2_5_FLASH_THINKING` |
| `gemini-3-flash` | `MODEL_PLACEHOLDER_M18` |
| `gemini-3.1-flash-image` | `MODEL_PLACEHOLDER_M21` |
| `gemini-3.1-flash-lite` | `MODEL_PLACEHOLDER_M50` |
| `gemini-3.5-flash-lite` | `MODEL_PLACEHOLDER_M198` |
| `gemini-3.8-flash-tiered` | `MODEL_PLACEHOLDER_M322` |
| `gemini-4-carbon-disabled` | `MODEL_PLACEHOLDER_M670` |
| `gemini-4-hydrogen-high` | `MODEL_PLACEHOLDER_M525` |
| `gemini-4-hydrogen-low` | `MODEL_PLACEHOLDER_M527` |
| `gemini-4-hydrogen-medium` | `MODEL_PLACEHOLDER_M526` |
| `gemini-4-hydrogen-sonar` | `MODEL_PLACEHOLDER_M578` |
| `gemini-4-hydrogen-tiered-high` | `MODEL_PLACEHOLDER_M530` |
| `gemini-4-hydrogen-tiered-xhigh` | `MODEL_PLACEHOLDER_M531` |
| `gemini-4-hydrogen-xhigh` | `MODEL_PLACEHOLDER_M528` |
| `gemini-4-neon-disabled` | `MODEL_PLACEHOLDER_M536` |
| `gemini-nano-banana-3` | `MODEL_PLACEHOLDER_M470` |

## `gemini-3.8-flash` family

- `gemini-3.8-flash-low` / `-medium` / `-high`: **403, HTML page** (still not
  served; the client now reports it as "the relay returned an HTML page … model
  likely not served").
- `gemini-3.8-flash-tiered`: **200**.
- Consequence: `MODEL_ROUTING` keeps only the served alias `gemini-3.8-flash`
  → `gemini-3.8-flash-tiered` (the former 3.7/3.6/3.5/3.1-pro/claude-4-6 routes
  point at ids absent from this catalog and were removed); `_STATIC_MODEL_ENUMS`
  is now an exact copy of the table above, pinned by a test.
