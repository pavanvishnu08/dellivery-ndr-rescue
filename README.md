# Dellivery NDR Rescue

AI-powered Non-Delivery Report (NDR) resolution system built as a modular monolith with FastAPI, PostgreSQL/SQLAlchemy, Google Gemini (`google-genai`), and a React/Vite/TypeScript/Tailwind CSS Operations Console.

> **Status:** Complete local implementation through final hackathon readiness (Days 1–5 + exact evaluator endpoints + Render blueprint). Deployment and live Gemini/PostgreSQL verification await cloud credentials and your confirmation before pushing.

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

---

## 3. Features
- **TMS Integration:** All 11 documented sandbox endpoints + tenant creation, `Authorization: Bearer <key>`, `<=30 req/min` per-key limiter, exponential backoff with jitter & `Retry-After`, pagination until `next_page is null`, `POST /api/webhooks/tms`.
- **Multilingual Conversation Agent:** English, Hinglish (Roman), Hindi (Devanagari), and Tamil (native script), 10-state machine, failure-specific flows for all 5 NDR reasons, mandatory read-back confirmation, `STOP` opt-out, abuse polite close, prompt-injection block, no-promise guardrails, honest `AIUsageLog`.
- **Safe Write-Back & Audit:** `ActionOrchestrator` with IST today-to-+3-day non-Sunday validation, live pincode serviceability checks, deterministic `Idempotency-Key`, lost-response reconciliation against shipment timeline, append-only PII-free `shipment_timeline`, durable DB-backed single reminder, and audited human takeover/resume.
- **Operations Console:** Live DB-backed `Overview`, filterable/sortable/paginated `NDR Shipments`, 4-tab `Shipment Detail`, WhatsApp-style `Conversations` workspace with operator messaging, and explicit `Metrics & Definitions`.
- **Exact Evaluator Endpoints:** Locked contracts gated behind `ENABLE_EVAL_ENDPOINTS`.

---

## 4. Technology Stack
- **Frontend:** React 18, Vite 6, TypeScript, Tailwind CSS, Lucide icons.
- **Backend:** Python 3.12, FastAPI, Pydantic v2, HTTPX.
- **Database:** PostgreSQL 15+ (SQLAlchemy 2.0 + Alembic migrations; SQLite supported for local tests).
- **AI:** Google Gemini (`google-genai` 1.60.0 structured JSON output).
- **Deployment:** Render (`render.yaml` Blueprint).
- **Testing:** Pytest + HTTPX (54 passed, 1 opt-in skipped).

---

## 5. Local Setup

### Prerequisites
- Python 3.12+
- Node.js 20+ and npm
- PostgreSQL 15+ (optional for unit tests; SQLite works locally)

### Environment Variables
Copy [.env.example](.env.example) to `.env` (never commit `.env`):
- `DATABASE_URL` — PostgreSQL URL (`postgres://` and `postgresql://` are auto-normalized to `postgresql+psycopg://`)
- `CORS_ORIGINS` — comma-separated allowed frontend origins
- `GEMINI_API_KEY`, `GEMINI_MODEL` — backend-only Gemini config
- `GEMINI_INPUT_COST_PER_1M_INR`, `GEMINI_OUTPUT_COST_PER_1M_INR` — optional; cost stays `null` if unset
- `TMS_BASE_URL`, `TMS_API_KEY`, `TMS_RATE_LIMIT_PER_MIN` (`<=30`) — backend-only TMS config
- `PII_HASH_SALT` — salt for SHA-256 customer phone hashes
- `EVAL_SESSION_SECRET` — seed for Fernet encryption of restart-safe `eval_sessions` table
- `OPS_AUTH_ENABLED` (`true` default — fail-closed `503` if unset), `OPS_ADMIN_USERNAME`, `OPS_ADMIN_PASSWORD` — Basic Auth protecting `/api/ops/*`
- `ENABLE_EVAL_ENDPOINTS` (`false` default), `EVAL_AGENT_MODE` (`auto` | `gemini` | `offline-baseline`)
- `VITE_API_BASE_URL` — public backend URL for frontend only (never put secrets in `VITE_*`)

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

### Operations API Authentication & Evaluator Test Credentials
All `/api/ops/*` endpoints are protected by fail-closed HTTP Basic Auth (`constant-time` comparison via `hmac.compare_digest`). No passwords are ever hardcoded or committed. Set `OPS_ADMIN_USERNAME` and `OPS_ADMIN_PASSWORD` in `.env` (or Render Secrets) and share test credentials with evaluators out-of-band. The frontend sign-in screen keeps entered credentials in browser `sessionStorage` only.

---

## 6. Deployment (Render)
Use the supplied [render.yaml](render.yaml) Blueprint:
1. Create a Render Blueprint pointing to this repository.
2. **Important for uptime through 31 Jan 2027:** upgrade `dellivery-ndr-rescue-db` to a persistent paid PostgreSQL plan (free DBs may expire after 30 days) and ensure web services do not rely on expiring trial resources.
3. Configure `sync: false` env vars in Render Dashboard (`CORS_ORIGINS`, `GEMINI_API_KEY`, `TMS_API_KEY`, `VITE_API_BASE_URL`).
4. Verify `GET /health` returns `"database": "connected"` and test frontend load in an incognito window.

---

## 7. Test & Evaluation Commands
```powershell
# Backend test suite
pytest tests -v

# Opt-in live read-only TMS sandbox test
$env:RUN_LIVE_TMS_TESTS="1"; $env:TMS_API_KEY="<your-key>"
pytest tests/test_tms_sandbox_live.py -v

# 300-conversation evaluation harness (read-only dataset)
python eval/eval_harness.py --dataset "../1797841775583-dellivery_pack_v1.1 (1)/sample_conversations.jsonl" --mode offline-baseline
python eval/eval_harness.py --dataset "../1797841775583-dellivery_pack_v1.1 (1)/sample_conversations.jsonl" --mode live

# Frontend typecheck & production build
cd frontend && npm run typecheck && npm run build
```

---

### Test Evaluator Endpoints Manually (Curl / PowerShell)
```powershell
# 1. Start conversation (returns exact {"conversation_id":"...","messages":[{"text":"..."}]})
$start = Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/eval/conversations" `
  -ContentType "application/json" `
  -Body '{"awb":"<sandbox-awb>","tms_api_key":"<sandbox-key>"}'

# 2. Send customer turn (returns exact {"messages":[{"text":"..."}]})
Invoke-RestMethod -Method Post `
  -Uri "http://localhost:8000/api/eval/conversations/$($start.conversation_id)/messages" `
  -ContentType "application/json" `
  -Body '{"text":"Kal shaam bhej do bhaiya"}'
```

## 8. Evaluator Endpoints (Locked Contracts)
Gated behind `ENABLE_EVAL_ENDPOINTS=true`. Always uses the **supplied `tms_api_key`**, never ignores it for any global env key.

- **`POST /api/eval/conversations`**
  - Request: `{"awb": "...", "tms_api_key": "..."}`
  - Response: `{"conversation_id": "...", "messages": [{"text": "..."}]}`
- **`POST /api/eval/conversations/{id}/messages`**
  - Request: `{"text": "..."}`
  - Response: `{"messages": [{"text": "..."}]}`

---

## 9. Implemented vs Incomplete Features
See [docs/final_audit.md](docs/final_audit.md) for full evidence-backed audit.

- **Implemented & Verified:** Modular backend, TMS client + rate limiter + retry + pagination + webhooks, repeatable NDR sync CLI (`python -m app.cli.sync_ndrs`), multilingual 10-state agent & guardrails, `ActionOrchestrator` + reconciliation, append-only timeline, single reminder, opt-out, human takeover, Ops Console + fail-closed HTTP Basic Auth, exact evaluator endpoints with **restart-safe Fernet-encrypted PostgreSQL `eval_sessions`**, Render Blueprint, Git hygiene audit.
- **Partially Complete / Pending External Setup:** Live Gemini evaluation (`GEMINI_API_KEY` unset locally), per-brand configuration (`BrandConfiguration` model & DB table implemented; runtime policy UI/editor deferred), PostgreSQL migrations against a live Postgres DB, live Render deployment & incognito verification.
- **Not Implemented:** Outbound AI voice calling (bonus feature), frontend Vitest/RTL automated tests, multi-role RBAC/SSO beyond Basic Auth, WhatsApp Business API adapter.
- **Blocked (External):** Webhook signature verification (undocumented by TMS sandbox).

---

## 10. Documentation Index
- [docs/discovery.md](docs/discovery.md) — 2-page pilot discovery & completed workflows
- [docs/data_analysis.md](docs/data_analysis.md) — Exact stats from 2,000 NDR events & 300 sample conversations
- [docs/database_schema.md](docs/database_schema.md) — PostgreSQL ERD & idempotency strategy
- [docs/tms_integration_plan.md](docs/tms_integration_plan.md) — Observed TMS contracts & sandbox guide
- [docs/final_audit.md](docs/final_audit.md) — System readiness audit
- [docs/evaluator_walkthrough.md](docs/evaluator_walkthrough.md) — Demo script & reviewer Q&A
- [docs/week_one_rollout.md](docs/week_one_rollout.md) — Controlled Week 1 pilot & rollback plan
- [docs/final_test_report.md](docs/final_test_report.md) — Full test & hygiene report
- [eval/results.md](eval/results.md) — 300-conversation evaluation & honest financial analysis

---

## 11. AI Usage Log
| Stage | AI Assistance Used | Verification |
|---|---|---|
| Days 1–5 + Final Readiness | Antigravity AI engineering assistant used to analyse pilot data via Python scripts, draft docs, scaffold FastAPI/SQLAlchemy/React code, write mocked/integration tests, and prepare Render config. | Every statistic computed directly from source JSONL via Python; live TMS sandbox schemas probed directly; Git history scanned; 51 pytest checks + `tsc`/`vite build` executed locally. |
| Final Verification Pass | Added repeatable NDR sync CLI (`app.cli.sync_ndrs`), fail-closed HTTP Basic Auth on `/api/ops/*` + frontend sign-in gate, restart-safe Fernet-encrypted `eval_sessions` table (`0004_eval_sessions_table`), and updated audit/matrix. | Verified **54 passed, 1 skipped** in `pytest`, `tsc`/`vite build` green, `.gitignore` excludes raw datasets, zero secrets/PII in Git history. |
| Runtime NDR Agent | `google-genai` Gemini model (`gemini-2.5-flash` configurable) for structured intent/entity extraction only — zero direct TMS calls. | Token/cost usage logged honestly in `ai_usage_logs` (`null` when unmeasured); live evaluation pending `GEMINI_API_KEY`. |
