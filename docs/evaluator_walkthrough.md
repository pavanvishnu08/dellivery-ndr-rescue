# Evaluator Walkthrough & Q&A — Dellivery NDR Rescue

## 1. Concise Demo Script (10–12 Minutes)

1. **Business problem:** ~18% of COD shipments fail attempt 1. Dellivery's 40-person Gurugram desk calls from spreadsheets and reaches ~35%, driving a **31% RTO rate** (₹150–₹200 two-way freight loss per RTO). Pilot goal: reach customers digitally within 30 min, rescue fixable failures, RTO <24%, reattempt success >70%, median resolution <2h, cost <₹10/rescued shipment (to be measured live).
2. **Operations console (`Overview`):** Show live DB-backed KPIs separating **Operational Pipeline & TMS Actions** (reattempts scheduled, address updates, confirmed RTOs) from **Verified Delivery Outcomes** (`delivered_at`). Highlight explicit formulas in `Metrics & Definitions`.
3. **Start a customer conversation:** Call `POST /api/eval/conversations` with `{"awb": "...", "tms_api_key": "..."}` (or open an active shipment in `NDR Shipments`). Point out the exact response shape and tailored opening message for the NDR reason.
4. **Wrong reschedule request validation:** Send an invalid/Sunday date (e.g., past date or Sunday). Show that Python rejects it without silently changing the date and asks the customer to pick a valid IST date (today to +3 days, no Sundays).
5. **Multilingual interaction:** Demonstrate Hinglish (`"parso shaam bhej do bhaiya"`), Hindi Devanagari (`"अब नहीं चाहिए, वापस ले जाइए।"`), or Tamil native script (`"பணம் இல்லை. ஆன்லைனில் செலுத்தலாமா?"`) with automatic language inference even when `preferred_language` is null.
6. **Confirm a valid customer action:** Show read-back confirmation (`awaiting_confirmation`) and confirm explicitly (`"Yes, correct"` / `"Haan sahi hai"`). Note zero TMS writes happen before confirmation.
7. **TMS write-back:** Show the `Actions` tab on the shipment detail page — deterministic `Idempotency-Key`, status `succeeded`, HTTP status code, and evidence-backed customer reply explicitly stating reattempt is *not delivered yet*.
8. **Append-only timeline:** Open the `Timeline` tab showing chronological Event IDs, AWB, actor, source, timestamp, and PII-redacted metadata.
9. **Human takeover:** Click **Take Over** on a conversation → AI replies & reminders pause immediately → send a manual operator message → click **Resume Automation** (clears pending AI actions safely).
10. **STOP & opt-out:** Send `"STOP"` (or `"stop bhejna band karo"`) → global `customer_opt_outs` suppression + reminder cancellation + TMS `opt-out` call + all future automated/operator messages blocked.
11. **Evaluation metrics:** Show [eval/results.md](../eval/results.md) (300 conversations, 99.00% outcome accuracy on offline baseline, 11/11 truncated pincode rejections, 0 unsafe/incorrect writes, honest `unmeasured` cost disclosure).
12. **Trade-offs & rollout plan:** Walk through [week_one_rollout.md](week_one_rollout.md) — controlled pilot cohort, daily human review, rollback triggers.

---

## 2. Prepared Reviewer Q&A

### Why did you choose this architecture?
A **modular monolith** (FastAPI + PostgreSQL/SQLAlchemy + React/Vite/TS) maximizes speed and operational simplicity for a 5-day pilot while preserving strict internal boundaries (`api/`, `services/`, `agents/`, `integrations/`, `models/`). It avoids distributed-system failure modes during early iteration while keeping clean seams to extract workers or swap channels (e.g., WhatsApp Business API) later.

### How do you prevent incorrect TMS actions?
1. The LLM **never** calls TMS APIs or picks endpoints; it only returns Pydantic-validated `StructuredExtraction` JSON.
2. Python `ActionOrchestrator` validates every business rule before persisting or calling TMS: shipment exists, NDR open & eligible, explicit customer confirmation, IST today-to-+3-day non-Sunday date, valid slot, 6-digit format + live `GET /v1/pincodes/{pincode}` serviceability (never inventing serviceability on lookup error), opt-out check, takeover check, and duplicate-action guard.
3. Database `CHECK` constraints, unique `idempotency_key`, and a 10-state machine enforce invariants even under concurrency.

### How do you handle lost TMS responses?
Before every write, we persist `ShipmentAction` with a deterministic `Idempotency-Key` (`pending` → `processing`). On timeout/network loss/exhausted 5xx, the action moves to `unknown` (never blindly issuing a new key). We immediately run `reconcile_action()` against `GET /v1/shipments/{awb}` and its timeline: if applied, it promotes to `succeeded`; if still ambiguous, it stays `unknown`, tells the customer honestly we are verifying without creating a duplicate, and any retry reuses the **exact same `Idempotency-Key`**.

### How do you protect customer data?
- Phone numbers, names, and stored full street addresses are stripped via `redactor.py` before reaching Gemini.
- Structured logs run through `PIIMaskingFilter` scrubbing phones, emails, bearer tokens, API keys, and `customer_name`/`address`.
- Database stores salted SHA-256 `customer_phone_hash` for opt-out lookups and redacts `raw_payload`, `webhook_events.payload`, and `shipment_timeline.event_metadata`.
- TMS and Gemini keys exist strictly server-side (`SecretStr`), never in `frontend/` or API responses. Evaluator keys stay ephemeral in memory only.

### What happens when the AI is uncertain?
Low-confidence extractions (`< 0.55`), SDK timeouts, or invalid JSON never trigger writes or guesses. The service logs the error in `ai_usage_logs` (with `null` tokens/cost — never invented), transitions safely to `awaiting_details`, and sends a concise localized clarification question (or escalates to the ops desk after repeated failure / no reply).

### How would you measure a real pilot in week one?
Track a controlled cohort against a matched baseline from the previous 4 weeks: contact rate within 30 min, customer reply rate, resolution rate, scheduled reattempts, **verified final deliveries** (`delivered_at`, tracked separately!), actual reattempt success rate, RTO rate, opt-out rate, human takeover rate, median resolution time, and `unknown`/failed TMS write counts.

### How do you calculate cost per rescued shipment?
`Total actual spend (Gemini token spend from ai_usage_logs + messaging vendor fees + allocated hosting/DB spend) ÷ count of verified delivered shipments`. We explicitly **exclude** unconfirmed/scheduled reattempts from the denominator and leave cost `null` until real billing data and explicit token rates exist — never claiming the ₹10 target early.
