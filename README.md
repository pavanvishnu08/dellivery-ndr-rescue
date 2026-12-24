# Dellivery NDR Rescue

AI-powered Non-Delivery Report (NDR) resolution system foundation — built with a modular monolith architecture (FastAPI + PostgreSQL/SQLAlchemy + Gemini + React/Vite/TypeScript/Tailwind CSS).

> **Status: Day 4 Write-Back, Timeline & Safety Complete.**  
> Dedicated `ActionOrchestrator` validates every confirmed customer decision, checks pincode serviceability (`GET /v1/pincodes/{pincode}`), enforces idempotency & unknown-outcome reconciliation, keeps an append-only PII-free `shipment_timeline`, runs durable DB-backed single reminders, enforces permanent `STOP` opt-out (with TMS sync), and pauses AI/reminders during human takeover (`0003_day4_safety_tables`). See [ARCHITECTURE.md](ARCHITECTURE.md) and [docs/tms_integration_plan.md](docs/tms_integration_plan.md).

---

## Project Structure

```text
dellivery-ndr-rescue/
  frontend/                 # React + Vite + TypeScript + Tailwind CSS ops shell
  backend/                  # Python FastAPI modular monolith
    app/
      main.py               # FastAPI entrypoint, CORS, exception handlers, middleware
      core/                 # Settings, structured JSON logging, PII masking, errors
      api/                  # HTTP routers (GET /health, POST /api/webhooks/tms)
      models/               # SQLAlchemy ORM models (brand, shipment, ndr, actions, timeline, webhooks, conversations, messages, opt-outs, ai_usage_logs, human_takeovers, reminders)
      schemas/              # Pydantic DTOs (tms.py, conversation.py)
      services/             # ndr_service, shipment_service, pincode_service, tms_action_service, action_orchestrator, timeline_service, takeover_service, reminder_service, conversation_service, pii_utils
      integrations/         # DelliveryTMSClient, rate limiter (<=30/min), typed TMS errors
      agents/               # gemini_agent, state_machine, guardrails, redactor, prompts, templates, cost_tracker
      database/             # SQLAlchemy engine, session factory, DB ping
    alembic/                # Alembic migrations (0001_day2_tms_integration, 0002_day3_conversation_agent, 0003_day4_safety_tables)
  docs/
    discovery.md            # Two-page pilot discovery document
    data_analysis.md        # Exact stats from 2,000 NDR events & 300 conversations
    database_schema.md      # PostgreSQL schema & append-only timeline design
    tms_integration_plan.md # TMS sandbox constraints, rate limits, idempotency plan
  eval/                     # Evaluation harness placeholder (Day 2+)
  tests/                    # Pytest + HTTPX automated tests
  ARCHITECTURE.md           # Modular monolith diagram & fixed eval API contracts
  .env.example              # Environment variable template (no real secrets)
  .gitignore                # Excludes .env, secrets, data dumps, node_modules, venv
```

---

## Evaluator Endpoint Contracts (Fixed)

These endpoints are **documented only** on Day 1 (no incomplete mocks) and must remain unchanged throughout development:

- `POST /api/eval/conversations`
  - Request: `{"awb": "...", "tms_api_key": "..."}`
  - Response: `{"conversation_id": "...", "messages": [{"text": "..."}]}`
- `POST /api/eval/conversations/{id}/messages`
  - Request: `{"text": "..."}`
  - Response: `{"messages": [{"text": "..."}]}`

---

## Local Setup & Run Instructions

### Prerequisites
- Python 3.12+
- Node.js 20+ and npm
- PostgreSQL 15+ (optional on Day 1 — `GET /health` reports DB readiness cleanly even when offline)

### 1. Environment Configuration
```bash
cp .env.example .env
# Fill in local values as needed. Never commit .env.
```

### 2. Backend (FastAPI)
```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Verify:
- Health endpoint: `http://localhost:8000/health`
- OpenAPI docs: `http://localhost:8000/docs`

### 3. Frontend (React + Vite + TypeScript + Tailwind CSS)
```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. The shell pings `GET /health` on load (via `VITE_API_BASE_URL`, defaulting to `http://localhost:8000`).

### 4. Database Migrations (PostgreSQL)
```bash
cd backend
alembic upgrade head
```

### 5. Automated Tests
From `dellivery-ndr-rescue/`:
```bash
pytest -v

# Optional non-destructive live sandbox smoke test (requires TMS_API_KEY)
$env:RUN_LIVE_TMS_TESTS="1"
$env:TMS_API_KEY="<your-sandbox-key>"
pytest tests/test_tms_sandbox_live.py -v
```

### 6. Sandbox Provisioning
See [docs/tms_integration_plan.md](docs/tms_integration_plan.md) for creating a tenant (`POST /v1/sandbox/tenants`), polling NDRs, inspecting shipments, creating test NDRs, and registering webhooks.

---

## Security Notes
- Never expose `TMS_API_KEY` or `GEMINI_API_KEY` in `frontend/`.
- Never commit `.env`, raw pilot-pack `.jsonl` files, or customer PII.
- All backend logs pass through the PII masking filter in `backend/app/core/logging.py`.
- Customer phone numbers and full street addresses must never be sent to Gemini.
