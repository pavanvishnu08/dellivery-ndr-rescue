# Final Test Report — Dellivery NDR Rescue

> **Date:** 2026-12-27 (post-commit `bebf455`)  
> **Scope:** Backend unit/integration tests, exact evaluator endpoint tests, lost-response tests, multilingual & any-language tests, customer web chat tests, safety tests, live Gemini `gemini-3.5-flash-lite` SDK probe, live Render endpoint probes, frontend build/typecheck, and Git security history metadata check.

---

## 1. Local Automated & SDK Test Results

| Suite / Check | Status | Result | Notes |
|---|---|---|---|
| `tests/test_ai_agent.py` | **PASS** | 10 passed | Includes `test_any_language_support_script_detection_and_reply_suggestion` and `test_gemini_error_logging_redacts_api_key` (`http_status=404`, key scrubbed) |
| `tests/test_cli_and_restart_persistence.py` | **PASS** | 2 passed | Encrypted `eval_sessions` survives restart; repeatable NDR sync CLI skips duplicates |
| `tests/test_config_and_errors.py` | **PASS** | 3 passed | Settings parsing, `tms_rate_limit_per_min <= 30`, PII-masked `AppError` |
| `tests/test_customer_chat.py` | **PASS** | 2 passed | Public `/api/chat/*` session flow, opt-out, takeover, shared agent/orchestrator |
| `tests/test_day4_orchestration_safety.py` | **PASS** | 10 passed | Reattempt, Sunday/range rejection, pincode validation, idempotency, lost response reconcile, RTO, opt-out, single reminder, takeover, append-only timeline |
| `tests/test_eval_endpoints.py` | **PASS** | 5 passed | Exact locked JSON contracts, `ENABLE_EVAL_ENDPOINTS` gating, supplied `tms_api_key`, lost response, EN/Hinglish/HI/TA native-script journeys, safety suite |
| `tests/test_health.py` | **PASS** | 4 passed | Unconfigured DB, connected SQLite, dynamic `ai_mode`/`ai_provider`/`ai_model`/`fallback_reason`, CORS, 404 JSON envelope |
| `tests/test_ops_api.py` | **PASS** | 3 passed | Fail-closed Basic Auth (`503`/`401`/`200`), overview/filter/detail/takeover/operator reply/resume |
| `tests/test_pii_masking.py` | **PASS** | 3 passed | Phones, emails, bearer tokens, secrets, JSON formatter |
| `tests/test_tms_client.py` | **PASS** | 9 passed | All 11 endpoints + tenant creation, retries, `429 Retry-After`, pagination, rate cap |
| `tests/test_tms_services_and_db.py` | **PASS** | 6 passed | NDR sync dedupe, timeline append-only, idempotency, IST date/Sunday rule, pincode check |
| `tests/test_webhooks.py` | **PASS** | 2 passed | `202` ingest, `200 duplicate: true`, `422` invalid event, `503` unconfigured DB |
| `tests/test_tms_sandbox_live.py` | **SKIPPED** | 1 skipped | Opt-in live sandbox test skipped (`RUN_LIVE_TMS_TESTS` / `TMS_API_KEY` not set locally) |
| **Combined Backend Pytest** | **PASS** | **59 passed, 1 skipped, 0 failed** | `python -m pytest tests -v` (`9.41s`) |
| **Frontend `tsc --noEmit` + `vite build`** | **PASS** | 0 errors, 1,589 modules | Built cleanly in `2.87s` (`dist/assets/index-Cgx62KyR.js 212.50 kB | gzip: 60.92 kB`) |
| **Live Gemini SDK Probe (`google-genai 1.60.0`)** | **PASS (`gemini-3.5-flash-lite`)** | `status=ok`, `6.41s`, `920` tokens | `gemini-2.5-flash`, `gemini-2.5-flash-lite`, `gemini-2.0-flash` returned `404 NOT_FOUND`; `gemini-flash-latest` returned `503 UNAVAILABLE`; `gemini-3.5-flash` succeeded (`1338` tokens) |
| **Evaluation Harness (300 convs)** | **PASS (`offline-baseline`)** | 297/300 (99.00%), 0 unsafe writes | See [eval/results.md](../eval/results.md). Live Gemini run (`--mode live`) not yet executed |
| **Git Security Metadata Check** | **PARTIAL** | `HEAD` clean; **`a5b0f1e`** retains historical key | `HEAD` `.env.example` has empty `GEMINI_API_KEY=` and `TMS_API_KEY=`; no `.env`/`.jsonl`/`.db`/`.zip` tracked; historical remote commit `a5b0f1e` still contains a 53-char `GEMINI_API_KEY` (kept unrewritten — rotate in Google AI Studio) |

---

## 2. Live Production Probes (2026-12-27T16:01 IST)

| Probe | Result | Finding |
|---|---|---|
| `GET https://dellivery-ndr-rescue-api.onrender.com/health` | `200 OK` | **Mismatch:** `version: "0.3.0"`, `database: "ok"`, `ai_mode: "deterministic_fallback"`, `ndr_events_count: 25`, `tms_configured: true` |
| `POST https://dellivery-ndr-rescue-api.onrender.com/api/eval/conversations` | **`404 Not Found`** | **FAIL:** Evaluator endpoint missing on deployed `0.3.0` codebase |
| `POST https://dellivery-ndr-rescue-api.onrender.com/api/chat/sessions` | **`404 Not Found`** | **FAIL:** Customer chat API missing on deployed `0.3.0` codebase |
| `POST https://dellivery-ndr-rescue-api.onrender.com/api/webhooks/tms` | **`404 Not Found`** | **FAIL:** Repo webhook route missing on deployed `0.3.0` codebase |
| `POST https://dellivery-ndr-rescue-api.onrender.com/api/v1/webhooks/tms` | `422 Unprocessable Entity` | Live `0.3.0` uses `/api/v1/webhooks/tms` |
| `GET https://dellivery-ndr-rescue-web.onrender.com/` & `/chat` | `200 OK` (503 bytes) | **Mismatch:** Serves different `dark:bg-black` SPA build than this repository |

---

## 3. Not Executed / Blocked Checks

| Check | Status | Reason |
|---|---|---|
| Live 300-conversation Gemini eval (`--mode live`) | **Not executed** | Takes ~20–30 min on live rate-limited API; single-turn live SDK check verified on `gemini-3.5-flash-lite` |
| Live sandbox TMS write-back against Render | **Blocked / FAIL** | Render runs mismatched `0.3.0` codebase; no `TMS_API_KEY` configured in local `backend/.env` |
| Live TMS webhook delivery verification | **Blocked / FAIL** | Path mismatch (`/api/webhooks/tms` → `404` vs `/api/v1/webhooks/tms` → `422`) and no signing header documented by TMS |
| Automated frontend component tests (Vitest/RTL) | **Not implemented** | Runner not installed in `frontend/package.json` |
| Hosting availability through Jan 31, 2027 | **FAIL / Unverified** | `render.yaml` specifies `plan: free` PostgreSQL (expires in 30 days, before Jan 31, 2027) |
