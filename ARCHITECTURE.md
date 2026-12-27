# Architecture — Dellivery NDR Rescue

## 1. Architectural Style: Modular Monolith

Dellivery NDR Rescue uses a **modular monolith** architecture to maximize engineering velocity during the 5-day FDE pilot while preserving strict internal boundaries that allow independent testing, safe AI guardrails, and future extraction if volume demands it.

### Technology Stack

| Layer | Choice |
|---|---|
| **Frontend** | React, Vite, TypeScript, Tailwind CSS |
| **Backend API** | Python 3.12, FastAPI |
| **Database** | PostgreSQL (SQLite/aiosqlite supported only for isolated unit tests) |
| **ORM** | SQLAlchemy 2.0 |
| **AI Model** | Google Gemini (`google-genai` SDK — structured intent/entity extraction only) |
| **Deployment** | Render |
| **Testing** | Pytest + HTTPX |

---

## 2. System Architecture Diagram

```mermaid
flowchart TB
    subgraph Client["Frontend (React + Vite + TypeScript + Tailwind)"]
        UI["Ops Console & Health Status Shell"]
    end

    subgraph Harness["External Evaluator"]
        EV["Eval Runner"]
    end

    subgraph Backend["FastAPI Modular Monolith (backend/app/)"]
        API["API Layer (api/) — REST + Eval Routes"]
        CORE["Core (core/) — Config, Security, Logging, PII Masking"]
        SVC["Business Logic (services/) — Policy Validator, Workflows, Takeover"]
        AGT["AI Agent (agents/) — PII Redactor + Gemini Intent Extractor"]
        INT["TMS Integration (integrations/) — Rate Limiter, Retries, Idempotency"]
        BG["Background Tasks — NDR Poller & Single Reminder Worker"]
        DBLayer["Database Layer (database/ + models/) — SQLAlchemy 2.0"]
    end

    subgraph External["External Systems & Storage"]
        PG[("PostgreSQL — Append-Only Timeline")]
        GEM["Gemini API (No Phone / Full Address)"]
        TMS["Dellivery TMS Sandbox / Production API"]
    end

    UI -->|"HTTPS JSON (no TMS key)"| API
    EV -->|"POST /api/eval/conversations"| API
    API --> SVC
    SVC --> AGT
    AGT -->|"Redacted Text Only"| GEM
    GEM -->|"Structured Intent JSON"| AGT
    AGT -->|"Proposed Action (untrusted)"| SVC
    SVC -->|"Validated Action + Idempotency-Key"| INT
    INT -->|"30 req/min, Retry on 5xx"| TMS
    TMS -->|"Paginated NDR Feed (50/page)"| BG
    BG --> SVC
    SVC --> DBLayer
    DBLayer --> PG
    CORE -.-> API
    CORE -.-> SVC
    CORE -.-> INT
```

---

## 3. Strict Module Separation

| Module | Directory | Responsibility | Prohibited |
|---|---|---|---|
| **API Layer** | `backend/app/api/` | HTTP routing (`GET /health`, `POST /api/webhooks/tms`, `/api/ops/*` overview/shipments/detail/takeover/resume/messages/reconcile/retry), request/response validation via Pydantic, status codes, CORS. | Direct SQL, raw Gemini calls, TMS HTTP calls. |
| **Core** | `backend/app/core/` | Environment settings, structured logging, PII masking filter, custom exceptions, security helpers. | Domain workflow rules. |
| **Schemas** | `backend/app/schemas/` | Pydantic DTOs for API inputs/outputs, observed TMS contracts (`tms.py`), and internal action contracts. | Persistence logic. |
| **Business Logic** | `backend/app/services/` | Day 2 TMS services (`ndr_service.py`, `shipment_service.py`, `pincode_service.py`, `tms_action_service.py`, `pii_utils.py`), Day 3 `conversation_service.py`, and Day 4 `action_orchestrator.py`, `timeline_service.py`, `takeover_service.py`, `reminder_service.py`. | Unvalidated execution of raw LLM output. |
| **AI Agent** | `backend/app/agents/` | `gemini_agent.py` (`google-genai` structured JSON output), `state_machine.py` (10 explicit states), `guardrails.py`, `redactor.py`, `prompts.py`, `templates.py`, `cost_tracker.py`. | **Executing TMS writes**, holding TMS API keys, committing DB state transitions directly. |
| **TMS Integration** | `backend/app/integrations/` | `DelliveryTMSClient` (`tms_client.py`), typed errors (`tms_errors.py`), sliding-window rate limiter (`rate_limiter.py`, ≤30 req/min), retries with `Retry-After`/jitter, mandatory `Idempotency-Key`. | Business policy decisions. |
| **Database & Models** | `backend/app/database/`, `backend/app/models/`, `backend/alembic/` | SQLAlchemy 2.0 models (`BrandConfiguration`, `Shipment`, `NDREvent`, `ShipmentAction`, `ShipmentTimeline`, `WebhookEvent`, `Conversation`, `Message`, `CustomerOptOut`, `AIUsageLog`, `HumanTakeover`, `Reminder`), Alembic migrations `0001`, `0002`, & `0003`, append-only timeline enforcement. | External network calls. |
| **Background Tasks** | `backend/app/services/` (worker entrypoint in Day 2+) | Periodic NDR feed polling (50/page), single reminder dispatch, retry queue sweep. | Bypassing idempotency or opt-out checks. |
| **Evaluation System** | `eval/` | Harness executing the 300 `sample_conversations.jsonl` scenarios against evaluator endpoints and computing action/guardrail accuracy. | Modifying source pilot-pack datasets. |

---

## 4. Safety Boundary: AI Never Executes TMS Actions

```mermaid
sequenceDiagram
    participant C as Customer / Eval
    participant S as Business Logic Service
    participant A as AI Agent (Gemini)
    participant V as Deterministic Validator
    participant T as TMS Integration
    participant DB as PostgreSQL

    C->>S: Incoming message text
    S->>DB: Check customer_opt_outs & human_takeovers
    alt Opted out or taken over
        S-->>C: Suppress AI / hand to desk
    else Active AI flow
        S->>A: Send PII-redacted conversation turn
        A-->>S: Structured intent + candidate fields (untrusted)
        S->>V: Validate action, dates (no Sunday, 0-3d), slot, pincode, confirmation, no-promise
        alt Invalid or missing confirmation
            V-->>S: Reject + next clarifying/read-back prompt
            S-->>C: Ask customer to correct or confirm
        else Valid & confirmed
            S->>DB: Persist ShipmentAction with Idempotency-Key
            S->>T: Execute TMS write with Idempotency-Key
            T-->>DB: Append immutable ShipmentTimeline event
            S-->>C: Confirm resolution
        end
    end
```

---

## 5. Evaluator Endpoint Contracts (Fixed — Do Not Change)

> [!IMPORTANT]
> These exact endpoint paths and JSON request/response schemas are contractually fixed for the entire project lifecycle. On Day 1 they are **documented only** — incomplete mock implementations are intentionally omitted until the real conversation engine lands on Day 2+.

### 5.1 Start Evaluation Conversation

- **Method & Path:** `POST /api/eval/conversations`
- **Request:**
```json
{
  "awb": "...",
  "tms_api_key": "..."
}
```
- **Response:**
```json
{
  "conversation_id": "...",
  "messages": [
    {
      "text": "..."
    }
  ]
}
```

### 5.2 Send Customer Turn

- **Method & Path:** `POST /api/eval/conversations/{id}/messages`
- **Request:**
```json
{
  "text": "..."
}
```
- **Response:**
```json
{
  "messages": [
    {
      "text": "..."
    }
  ]
}
```

**Security rule for evaluator endpoints:** `tms_api_key` is kept strictly server-side in memory/encrypted session context for the evaluation call, never logged, never persisted in plaintext, and never returned to any client response.

---

## 6. Security & PII Architecture

- **Secrets:** Managed exclusively via environment variables (`.env` gitignored; `.env.example` committed with placeholders only).
- **TMS Credentials:** Server-side only; zero TMS API keys anywhere in `frontend/`.
- **AI Redaction:** Before any text reaches Gemini, phone numbers and stored full street addresses are stripped/tokenized (`<PHONE>`, `<ADDR_LINE>`).
- **Log Masking:** Global Python `logging.Filter` scrubs 10-digit Indian mobile numbers, `Authorization`/`X-API-Key`/`tms_api_key` values, bearer tokens, emails, and address-like fields before emitting structured JSON logs.
- **Auditability:** `shipment_timeline` is append-only; no row updates or deletes are permitted in application code or database grants.

---

## 7. Deployment Topology (Render)

- **Web Service (`backend`):** FastAPI served by `uvicorn` / `gunicorn`, connecting to managed **Render PostgreSQL** via `DATABASE_URL`.
- **Static Site (`frontend`):** Vite production build (`dist/`) served with `VITE_API_BASE_URL` pointing to the FastAPI backend URL.
- **Background Worker (Day 2+):** Lightweight worker process or scheduled job running NDR polling (50/page, ≤30 req/min) and single-reminder sweeps.
- **Health Check:** Render readiness/liveness probe targets `GET /health`.

---

## 8. Key Architecture Trade-Offs

| Decision | Benefit | Trade-Off / Mitigation |
|---|---|---|
| **Modular monolith** vs microservices | Zero network hops between agent, validator, and DB; fast 5-day iteration. | Single deployable unit; clean package boundaries preserve future extraction seams. |
| **LLM proposes, Python validates & executes** | Eliminates hallucinated endpoints, unconfirmed writes, Sunday dates, and discount promises. | Slightly more deterministic code; well worth the safety guarantee on courier penalties. |
| **In-memory `EvalSessionStore`** for supplied evaluator `tms_api_key` | Never persists plaintext third-party API keys in PostgreSQL or logs. | Bound to single backend worker process; swap for encrypted Redis/TTL store for horizontal scaling. |
| **Polling primary, webhooks supplementary** | Immune to documented dropped TMS webhooks. | Slight ingestion lag (mitigated by 50/page pagination within <=30 req/min budget). |
| **Templates for critical confirmations & guardrails** | Zero chance of unauthorized discount/refund/delivery-guarantee phrasing across 4 languages. | Less free-form variety on policy turns, higher reliability & compliance. |
| **Honest `null` metrics when unmeasured** | Never misleads stakeholders with fake delivery rates or premature ₹10 cost claims. | Requires live `GEMINI_API_KEY`, explicit pricing env vars, and TMS delivery callbacks to populate. |
