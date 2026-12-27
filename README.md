# Dellivery NDR Rescue

AI-powered Non-Delivery Report (NDR) resolution system built as a modular monolith with FastAPI, PostgreSQL/SQLAlchemy, Google Gemini (`google-genai`), and a React/Vite/TypeScript/Tailwind CSS Operations Console + public WhatsApp-style Customer Web Chat.

> **Current Submission Status (audited 2026-12-27):**
> - **GitHub (`main`):** Complete local implementation through final hackathon readiness, customer web chat (`/chat`), any-language support, and Gemini `gemini-3.5-flash-lite` diagnostics (**59 passed, 1 skipped** in `pytest`; frontend `tsc` + `vite build` green).
> - **Live Render URLs — DEPLOYMENT MISMATCH (`FAIL` until redeployed from this repo):**
>   - `https://dellivery-ndr-rescue-api.onrender.com` currently serves a **different `0.3.0` codebase** (`ai_mode: "deterministic_fallback"`, `POST /api/eval/conversations` → **`404`**, `POST /api/chat/sessions` → **`404`**, `POST /api/webhooks/tms` → **`404`**, `POST /api/v1/webhooks/tms` → `422`).
>   - `https://dellivery-ndr-rescue-web.onrender.com` currently serves a matching different SPA shell (`dark:bg-black`).
>   - Point both Render services to **`pavanvishnu08/dellivery-ndr-rescue` (`main`)** and set the env vars below before final submission.
> - **Security Hygiene Note:** `HEAD` (`.env.example`) is clean with empty placeholders (`GEMINI_API_KEY=`, `TMS_API_KEY=`). However, historical remote commit **`a5b0f1e`** (kept unrewritten per owner choice) still contains a 53-character `GEMINI_API_KEY` in `.env.example` — **revoke/rotate that key** in Google AI Studio if not already done.

---

## Live Links & Routes

| Surface | URL | Status (2026-12-27) |
| --- | --- | --- |
| **GitHub Repository** | https://github.com/pavanvishnu08/dellivery-ndr-rescue | **Live (`main`)** |
| **Backend API** | https://dellivery-ndr-rescue-api.onrender.com | **Mismatch (`0.3.0` deployed; `/api/eval/*` → `404`)** |
| **Frontend Ops Console** | https://dellivery-ndr-rescue-web.onrender.com | **Mismatch (different SPA shell deployed)** |
| **Customer Web Chat (in this repo)** | `<frontend-url>/chat` *(or `/chat?awb=<AWB>`)* | **Verified locally; `404` API on current Render deploy** |
| **Health Check** | `GET <backend-url>/health` | Live `0.3.0` returns `ai_mode: "deterministic_fallback"`; this repo returns live `ai_mode`, `ai_provider`, `ai_model`, `gemini_configured`, `tms_configured`, `webhook_url_configured`, `eval_endpoints_enabled`, `fallback_reason` |

---

## 1. Business Problem
Roughly **18%** of Cash-on-Delivery (COD) shipments fail on attempt 1 (NDR). Dellivery's 40-person Gurugram desk calls manually from spreadsheets and reaches only **~35%**, contributing to a **31% RTO rate** (₹150–₹200 two-way freight loss per RTO).

**Pilot targets (4 weeks):**
- Reduce RTO from **31% → <24%**.
- Reattempt success **>70%** (*verified delivered* ÷ *scheduled reattempts*).
- Median resolution time **<2 hours**.
- Cost per rescued shipment **<₹10** (*subject to actual measured billing*).

---

## 2. Architecture
See [ARCHITECTURE.md](ARCHITECTURE.md) for Mermaid diagrams, safety boundaries, trade-offs, and DB schema ([docs/database_schema.md](docs/database_schema.md)).

- **Modular monolith:** strict separation across `api/`, `core/`, `schemas/`, `services/`, `integrations/`, `agents/`, `database/`, `models/`.
- **AI safety boundary:** Gemini extracts structured intent/entities from PII-redacted text **only** and never calls TMS APIs. Deterministic Python rules validate every action before execution.
- **Shared provider selection:** `EVAL_AGENT_MODE` (`auto` | `gemini` | `offline-baseline`) governs **both** `/api/eval/*` and `/api/chat/*` via `_resolve_agent()`.

---

## 3. Features
- **TMS Integration:** All 11 documented sandbox endpoints + tenant creation, `Authorization: Bearer <key>`, `<=30 req/min` per-key limiter, exponential backoff with jitter & `Retry-After`, pagination until `next_page is null`, `POST /api/webhooks/tms` (note: live `0.3.0` deployment uses `/api/v1/webhooks/tms`).
- **Any-Language Conversation Agent:** Unicode script detection (`en`, `hinglish`, `hi`, `ta`, `te`, `kn`, `ml`, `bn`, `gu`, `pa`, `or`, `ar`, `zh`, `ja`, `ko`, `ru`, etc.), curated native templates (`en`/`hinglish`/`hi`/`ta` + `te`/`kn`/`bn` openings/reattempt/opt-out), and policy-filtered Gemini `reply_suggestion` for arbitrary languages (safe fallback to `"en"` on offline mode or forbidden promises). 10-state machine, failure-specific flows for all 5 NDR reasons, mandatory read-back confirmation, `STOP` opt-out, abuse polite close, prompt-injection block, no-promise guardrails, honest `AIUsageLog`.
- **Safe Write-Back & Audit:** `ActionOrchestrator` with IST today-to-+3-day non-Sunday validation, live pincode serviceability checks, deterministic `Idempotency-Key`, lost-response reconciliation against shipment timeline, append-only PII-free `shipment_timeline`, durable DB-backed single reminder, and audited human takeover/resume.
- **Customer Web Chat (`/chat` & `/api/chat/*`):** Public WhatsApp-style customer interface reusing the exact same `ConversationService`, `_resolve_agent`, `ActionOrchestrator`, `PincodeService`, and `ReminderService` as evaluator endpoints, using backend-only credentials (never exposed to customers). Supports 5s polling for human operator replies and reminders.
- **Operations Console:** Live DB-backed `Overview`, filterable/sortable/paginated `NDR Shipments`, 4-tab `Shipment Detail`, WhatsApp-style `Conversations` workspace with operator messaging, and explicit `Metrics & Definitions`.
- **Exact Evaluator Endpoints:** Locked contracts gated behind `ENABLE_EVAL_ENDPOINTS`.

---

## 4. Technology Stack
- **Frontend:** React 18, Vite 6, TypeScript, Tailwind CSS, Lucide icons.
- **Backend:** Python 3.12, FastAPI, Pydantic v2, HTTPX.
- **Database:** PostgreSQL 15+ (SQLAlchemy 2.0 + Alembic migrations; SQLite supported for local tests).
- **AI:** Google Gemini (`google-genai` 1.60.0 structured JSON output, default model **`gemini-3.5-flash-lite`** — `gemini-2.5-flash` returned `404 NOT_FOUND` for new-user API keys).
- **Deployment:** Render (`render.yaml` Blueprint).
- **Testing:** Pytest + HTTPX (**59 passed, 1 opt-in skipped**).

---

## 5. Local Setup

### Prerequisites
- Python 3.12+
- Node.js 20+ and npm
- PostgreSQL 15+ (optional for unit tests; SQLite works locally)

### Environment Variables
Copy [.env.example](.env.example) to `.env` (never commit `.env` or paste real keys into `.env.example`):
- `DATABASE_URL` — PostgreSQL URL (`postgres://` and `postgresql://` are auto-normalized to `postgresql+psycopg://`)
- `CORS_ORIGINS` — comma-separated allowed frontend origins (no trailing slash, no path)
- `GEMINI_API_KEY`, `GEMINI_MODEL` (`gemini-3.5-flash-lite`) — backend-only Gemini config
- `GEMINI_INPUT_COST_PER_1M_INR`, `GEMINI_OUTPUT_COST_PER_1M_INR` — optional; cost stays `null` if unset
- `TMS_BASE_URL`, `TMS_API_KEY`, `TMS_RATE_LIMIT_PER_MIN` (`<=30`), `TMS_WEBHOOK_URL` — backend-only TMS config
- `PII_HASH_SALT` — salt for SHA-256 customer phone hashes
- `EVAL_SESSION_SECRET` — seed for Fernet encryption of restart-safe `eval_sessions` table
- `OPS_AUTH_ENABLED` (`true` default — fail-closed `503` if unset), `OPS_ADMIN_USERNAME`, `OPS_ADMIN_PASSWORD` — Basic Auth protecting `/api/ops/*`
- `ENABLE_EVAL_ENDPOINTS` (`false` default in `.env.example`; `true` in `render.yaml`), `EVAL_AGENT_MODE` (`auto` | `gemini` | `offline-baseline`; affects **both** `/api/eval/*` and `/api/chat/*`)
- `VITE_API_BASE_URL` — public backend base URL for frontend only (do **not** append `/api`; never put secrets in `VITE_*`)

### Database Setup & Real Sandbox NDR Sync
```powershell
cd backend
pip install -r requirements.txt
alembic upgrade head

# Repeatable, duplicate-safe sync of REAL sandbox NDR events (requires DATABASE_URL & TMS_API_KEY)
python -m app.cli.sync_ndrs --status open --per-page 50 --max-pages 2
# Add --create-tables only for local SQLite bootstrap without Alembic
```
Optional local demo seed (clearly labelled `DEMO`, zero fake delivered counts or costs):
```powershell
$env:DATABASE_URL="sqlite:///./demo_ndr.db"
python backend/scripts/seed_demo.py
```

### Run Backend & Frontend
```powershell
# Backend (from dellivery-ndr-rescue/backend)
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Frontend (from dellivery-ndr-rescue/frontend)
npm install
npm run dev
```
- Ops Console: `http://localhost:5173/`
- Customer Web Chat: `http://localhost:5173/chat` *(or `/chat?awb=DLV_DEMO_1001` with seeded demo DB)*

### Operations API Authentication & Evaluator Test Credentials
All `/api/ops/*` endpoints are protected by fail-closed HTTP Basic Auth (constant-time `hmac.compare_digest`; returns `503` if credentials are unset, `401` if missing/invalid). No passwords are ever hardcoded or committed.
- Configure `OPS_ADMIN_USERNAME` and `OPS_ADMIN_PASSWORD` in local `.env` or Render Dashboard Secrets.
- Share evaluator credentials out-of-band (never commit to Git).
- The React sign-in gate stores entered credentials in browser `sessionStorage` only.
- Auth does **not** block `/health`, `/api/webhooks/tms`, `/api/eval/*`, or `/api/chat/*`.

---

## 6. Deployment (Render)
Use [render.yaml](render.yaml):
1. Verify **both** Render services (`dellivery-ndr-rescue-api` and `dellivery-ndr-rescue-web`) point to **`https://github.com/pavanvishnu08/dellivery-ndr-rescue`**, branch **`main`**.
2. **Hosting availability through January 31, 2027 (`FAIL` until upgraded):** `render.yaml` currently specifies `plan: free` for `dellivery-ndr-rescue-db`. Render free PostgreSQL databases expire after 30 days (before Jan 31, 2027, which is 35 days from 2026-12-27). Upgrade PostgreSQL to a persistent paid plan (Starter+) and verify active billing.
3. Configure `sync: false` env vars in Render Dashboard:
   - API: `CORS_ORIGINS=https://dellivery-ndr-rescue-web.onrender.com`, `GEMINI_API_KEY=<fresh-key>`, `GEMINI_MODEL=gemini-3.5-flash-lite`, `TMS_API_KEY=<sandbox-key>`, `OPS_ADMIN_PASSWORD=<strong-password>`, `TMS_WEBHOOK_URL=https://dellivery-ndr-rescue-api.onrender.com/api/webhooks/tms`
   - Web: `VITE_API_BASE_URL=https://dellivery-ndr-rescue-api.onrender.com` *(rebuild static site after changing)*
4. Trigger **Manual Deploy → Clear build cache & deploy** on both services.
5. Verify `GET https://dellivery-ndr-rescue-api.onrender.com/health` returns `"version": "0.1.0"`, `"database": "connected"`, `"ai_mode": "gemini"`, `"ai_model": "gemini-3.5-flash-lite"`, `"gemini_configured": true`, and `"eval_endpoints_enabled": true`.
6. Register the TMS webhook (`POST /v1/webhooks` with `{"url":"https://dellivery-ndr-rescue-api.onrender.com/api/webhooks/tms"}`) using the same `TMS_API_KEY`.

---

## 7. Test & Evaluation Commands
```powershell
# Backend test suite (latest: 59 passed, 1 skipped)
pytest tests -v

# Opt-in live read-only TMS sandbox test
$env:RUN_LIVE_TMS_TESTS="1"; $env:TMS_API_KEY="<your-key>"
pytest tests/test_tms_sandbox_live.py -v

# 300-conversation evaluation harness (read-only dataset)
python eval/eval_harness.py --dataset "../1797841775583-dellivery_pack_v1.1 (1)/sample_conversations.jsonl" --mode offline-baseline
python eval/eval_harness.py --dataset "../1797841775583-dellivery_pack_v1.1 (1)/sample_conversations.jsonl" --mode live

# Frontend typecheck & production build (latest: 0 errors, 1,589 modules)
cd frontend && npm run typecheck && npm run build
```

---

## 8. Evaluator Endpoints (Locked Contracts)
Gated behind `ENABLE_EVAL_ENDPOINTS=true`. Always uses the **evaluator-supplied `tms_api_key`**, never ignores it for any global env key.

- **`POST /api/eval/conversations`**
  - Request: `{"awb": "...", "tms_api_key": "..."}`
  - Response: `{"conversation_id": "...", "messages": [{"text": "..."}]}`
- **`POST /api/eval/conversations/{id}/messages`**
  - Request: `{"text": "..."}`
  - Response: `{"messages": [{"text": "..."}]}`

```powershell
# Test against live or local backend (replace base URL once this repo is deployed to Render)
$base = "http://localhost:8000"
$start = Invoke-RestMethod -Method Post -Uri "$base/api/eval/conversations" `
  -ContentType "application/json" `
  -Body '{"awb":"<sandbox-awb>","tms_api_key":"<sandbox-key>"}'

Invoke-RestMethod -Method Post `
  -Uri "$base/api/eval/conversations/$($start.conversation_id)/messages" `
  -ContentType "application/json" `
  -Body '{"text":"Kal shaam bhej do bhaiya"}'
```

---

## 9. Implemented vs Incomplete Features
See [docs/final_audit.md](docs/final_audit.md) for the full evidence-backed PASS/PARTIAL/FAIL matrix.

- **Implemented & Locally Verified:** Modular backend, TMS client + rate limiter + retry + pagination + webhooks, repeatable NDR sync CLI (`python -m app.cli.sync_ndrs`), any-language agent & guardrails, live `GeminiNDRAgent` structured extraction on `gemini-3.5-flash-lite` (`6.41s`, `status=ok`), `ActionOrchestrator` + reconciliation, append-only timeline, single reminder, opt-out, human takeover, public `/chat` web chat, Ops Console + fail-closed HTTP Basic Auth, exact evaluator endpoints with restart-safe Fernet-encrypted `eval_sessions`, live AI diagnostic fields on `/health`, Render Blueprint.
- **Partially Complete:** Live 300-conversation Gemini evaluation (`--mode live` not yet run), per-brand configuration (`BrandConfiguration` table exists; admin CRUD UI deferred), deterministic fallback templates for TMS confirmations/reminders (`en`/`hinglish`/`hi`/`ta` curated, other languages fall back to `"en"`), historical secret hygiene (`HEAD` clean; `a5b0f1e` remains in remote history until rotated/rewritten).
- **Not Implemented:** Outbound AI voice calling (bonus feature), background polling worker & SSE stream, frontend Vitest/RTL automated tests, multi-role RBAC/SSO beyond Basic Auth, WhatsApp Business API adapter.
- **Blocked / Failing Externally:** Live Render deployment currently serves a different `0.3.0` codebase (`/api/eval/conversations` → `404`), PostgreSQL free-tier expiry risk before Jan 31, 2027, webhook signature verification (undocumented by TMS sandbox).

---

## 10. Documentation Index
- [docs/discovery.md](docs/discovery.md) — 2-page pilot discovery & completed workflows
- [docs/data_analysis.md](docs/data_analysis.md) — Exact stats from 2,000 NDR events & 300 sample conversations
- [docs/database_schema.md](docs/database_schema.md) — PostgreSQL ERD & idempotency strategy
- [docs/tms_integration_plan.md](docs/tms_integration_plan.md) — Observed TMS contracts & sandbox guide
- [docs/final_audit.md](docs/final_audit.md) — Final hackathon submission audit
- [docs/evaluator_walkthrough.md](docs/evaluator_walkthrough.md) — Demo script & reviewer Q&A
- [docs/week_one_rollout.md](docs/week_one_rollout.md) — Controlled Week 1 pilot & rollback plan
- [docs/final_test_report.md](docs/final_test_report.md) — Full test & hygiene report
- [eval/results.md](eval/results.md) — 300-conversation evaluation & honest financial analysis

---

## 11. AI Usage Log
| Stage | AI Assistance Used | Verification |
|---|---|---|
| Days 1–5 + Final Readiness | Antigravity AI engineering assistant used to analyse pilot data via Python scripts, draft docs, scaffold FastAPI/SQLAlchemy/React code, write mocked/integration tests, and prepare Render config. | Every statistic computed directly from source JSONL via Python; live TMS sandbox schemas probed directly. |
| Customer Web Chat, Any-Language & Gemini Diagnostics | Added public `/chat` + `/api/chat/*` (`f0f044f`), Unicode script detection & Gemini `reply_suggestion` (`c5b886b`), updated default model from dead `gemini-2.5-flash` (`404`) to `gemini-3.5-flash-lite` + live `/health` AI diagnostics & redacted error logging (`bebf455`). | Verified **59 passed, 1 skipped** in `pytest`; frontend `tsc --noEmit` + `vite build` (1,589 modules, 0 errors); live `GeminiNDRAgent.extract_turn` succeeded in `6.41s` on `gemini-3.5-flash-lite`. |
| Final Audit | Probed live Render URLs, audited Git history for `.env.example` metadata, corrected outdated README/audit claims (deployment mismatch, model default, test counts, historical commit `a5b0f1e`, free DB expiry risk). | All statuses backed directly by live HTTP probes, `git log`/`show` metadata, and local test output. |
| Runtime NDR Agent | `google-genai` Gemini model (`gemini-3.5-flash-lite` default, configurable via `GEMINI_MODEL`) for structured intent/entity extraction and policy-filtered any-language `reply_suggestion` — zero direct TMS calls. | Token/cost usage logged honestly in `ai_usage_logs` (`null` when unmeasured). |
