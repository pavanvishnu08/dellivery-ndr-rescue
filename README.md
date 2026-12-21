# Dellivery NDR Rescue

AI-powered Non-Delivery Report (NDR) resolution system foundation — built with a modular monolith architecture (FastAPI + PostgreSQL/SQLAlchemy + Gemini + React/Vite/TypeScript/Tailwind CSS).

> **Status: Day 1 Foundation Complete.**  
> No real TMS writes, WhatsApp integration, or full AI agent execution are enabled yet. See [ARCHITECTURE.md](ARCHITECTURE.md) and `docs/` for the full engineering blueprint.

---

## Project Structure

```text
dellivery-ndr-rescue/
  frontend/                 # React + Vite + TypeScript + Tailwind CSS ops shell
  backend/                  # Python FastAPI modular monolith
    app/
      main.py               # FastAPI entrypoint, CORS, exception handlers, middleware
      core/                 # Settings, structured JSON logging, PII masking, errors
      api/                  # HTTP routers (Day 1: GET /health)
      models/               # SQLAlchemy ORM base (domain models land in Day 2)
      schemas/              # Pydantic DTOs
      services/             # Deterministic business logic & policy rules (Day 2+)
      integrations/         # TMS API client, rate limiter, retries (Day 2+)
      agents/               # PII redactor & Gemini intent extractor (Day 2+)
      database/             # SQLAlchemy engine, session factory, DB ping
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

### 4. Automated Tests
From `dellivery-ndr-rescue/`:
```bash
pytest
```

---

## Security Notes
- Never expose `TMS_API_KEY` or `GEMINI_API_KEY` in `frontend/`.
- Never commit `.env`, raw pilot-pack `.jsonl` files, or customer PII.
- All backend logs pass through the PII masking filter in `backend/app/core/logging.py`.
- Customer phone numbers and full street addresses must never be sent to Gemini.
