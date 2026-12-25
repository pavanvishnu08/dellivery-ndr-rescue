# Discovery Document — Dellivery NDR Rescue Pilot

**Prepared for:** Ritu Malhotra (Head of Last-Mile Operations), Karan (TMS Engineering), Fatima (NDR Desk Lead)  
**Scope:** 5-day FDE pilot foundation & 4-week operational target

---

## 1. Business Problem

Approximately **18% of Cash-on-Delivery (COD) shipments** fail on their first delivery attempt, generating a Non-Delivery Report (NDR). Dellivery's 40-person NDR desk in Gurugram manually calls customers from a spreadsheet and reaches only **~35%** — frequently after the courier has already marked the shipment for Return-to-Origin (RTO). Each RTO costs the brand **₹150–₹200** in two-way freight, driving brand churn and making the current **31% RTO rate** unsustainable.

## 2. Users & Stakeholders

| Stakeholder | Role | Primary Need |
|---|---|---|
| **Ritu Malhotra** | Head of Last-Mile Ops (Sponsor) | Reduce RTO below 24%, track rescue count and cost per rescued shipment (<₹10). |
| **Fatima** | NDR Desk Lead | Full live visibility across conversations, easy human takeover, abusive/no-reply handling. |
| **Gurugram NDR Agents (40)** | Daily Operators | Clear exception queue (no-reply after 1 reminder, escalations, abusive chats). |
| **Karan** | TMS Engineer | Zero double-booked re-attempts, strict rate-limit compliance (30 req/min), idempotent writes. |
| **D2C Brands (10 in feed)** | Customers / Contract Owners | No unauthorized discounts/refunds/free-delivery promises; lower RTO freight cost. |
| **Couriers** | Field Delivery | Accurate, de-duplicated next-run instructions in the courier app. |
| **End Consumers** | Recipients | Fast outreach in their preferred language (English, Hindi, Hinglish, Tamil) and respect for `STOP`. |

## 3. Existing NDR Workflow

1. Courier marks failed delivery attempt in TMS (`attempt_no` 1 or 2).
2. NDR events accumulate in spreadsheets exported/viewed by the Gurugram desk.
3. Agents manually phone customers during desk hours — reaching only ~35%.
4. Many shipments miss the next-run cutoff and convert to RTO automatically.
5. Manual re-entries and un-idempotent retries risk duplicate courier runs and brand SLA penalties.

## 4. Main Operational Problems

- **Slow outreach & low contact rate:** Manual calling misses the 30-minute window and reaches ~35%.
- **Multilingual gap:** 30.65% of NDR records lack `preferred_language`, and customers frequently reply in Hinglish (29.33%), Hindi (23.00%), and Tamil (16.33%).
- **Duplicate write hazard:** Retrying TMS writes without `Idempotency-Key` previously booked the same shipment twice.
- **Unreliable TMS infrastructure:** 30 req/min per-key limit, intermittent 500s, and dropped webhooks.
- **Invalid address updates:** Missing house numbers, missing landmarks, and unserviceable/truncated pincodes (20% of sample address updates start with a 5-digit typo).
- **Policy & legal exposure:** Past desk offers of 10% discounts resulted in brand chargebacks; legal prohibits sending phone numbers or full addresses to third-party AI logs and requires permanent `STOP` opt-out.

## 5. Target Pilot Workflow

1. **Ingest:** Background poller fetches paginated NDR feed (50/page) from TMS (supplemented later by webhooks), deduplicating on `ndr_id`.
2. **Engage (<30 min):** System initiates chat in customer's inferred language (falling back cleanly when `preferred_language` is null), respecting opt-out registry.
3. **Understand (AI, PII-redacted):** Gemini extracts intent and structured entities only — **never** customer phone numbers or full addresses in outbound LLM prompts/logs.
4. **Validate (Deterministic Python Rules):** Backend validates re-attempt date (today to +3 days, no Sundays), slot (`morning` / `afternoon` / `evening`), pincode format + TMS serviceability, explicit read-back confirmation, no-promise guardrails, and opt-out blocklist.
5. **Write-back (Idempotent TMS Call):** Approved action executes once with a persisted `Idempotency-Key` and appends to the immutable `shipment_timeline`.
6. **Escalate / Remind:** Non-responders receive **exactly 1 reminder**, then move to the desk takeover queue. Abusive customers are closed politely with no write-back. Any conversation can be taken over by the NDR desk.

## 6. Success Metrics (4-Week Pilot)

| Metric | Baseline | Target | Measurement Basis |
|---|---:|---:|---|
| RTO rate (pilot brands) | 31% | **< 24%** | Final TMS shipment disposition |
| Re-attempt success rate | — | **> 70%** | Delivered / Scheduled re-attempts |
| Median resolution time | — | **< 2 hours** | `attempted_at` → confirmed action / escalation |
| Cost per rescued shipment | — | **< ₹10** | Actual LLM + messaging + infra spend ÷ **delivered** rescues (to be measured) |
| First-contact SLA | ~35% phone | **100% digital within 30 min** | Non-opted-out NDRs messaged within 30 min |

> [!IMPORTANT]
> **Scheduled Re-attempt ≠ Successfully Delivered Shipment.** A *scheduled re-attempt* (or address update / prepaid link sent) is an **attempted rescue** recorded in `shipment_actions`. A shipment counts as **rescued / delivered** only when the TMS confirms final delivery on the subsequent courier run. Both metrics must be reported separately so rescue rates and cost per rescued shipment are never overstated.

## 7. Functional Scope (Pilot)

- Paginated TMS NDR ingestion (rate-limited, retry-safe) + idempotent event storage.
- Multilingual customer conversation engine (English, Hindi, Hinglish, Tamil) with read-back confirmation.
- Deterministic validation for reschedule (today to +3 days, no Sundays, 3 slots), address correction (house/flat + landmark + pincode check), COD-to-prepaid link request, and confirmed RTO.
- Immediate `STOP` opt-out registration + permanent send suppression.
- Policy guardrails: no discounts, refunds, or free-delivery promises; polite close on abuse; redirect off-topic queries.
- Single automated reminder followed by desk escalation queue.
- Ops console with conversation viewer, append-only shipment timeline, and human takeover.
- Fixed evaluator API contract (`POST /api/eval/conversations`, `POST /api/eval/conversations/{id}/messages`).
- Cost telemetry hook to record per-conversation LLM/channel cost against the ₹10 target.

## 8. Non-Functional Requirements

- **Security & Privacy:** Zero customer phone numbers or full addresses sent to Gemini or written unmasked to logs; secrets solely in environment variables; TMS API keys never sent to frontend.
- **Reliability & Safety:** Idempotent writes (`Idempotency-Key`), bounded retries with exponential backoff on 5xx, token-bucket rate limiter (≤30 req/min/key), append-only audit timeline.
- **Latency & SLA:** First outbound touch within 30 minutes of `attempted_at`; responsive ops UI.
- **Maintainability & Testability:** Modular monolith with clear layer separation, Pytest + HTTPX suite, structured JSON logging.

## 9. Out of Scope (Pilot)

- Real WhatsApp Business API provisioning (channel adapter interface only for now).
- Voice/IVR calling or outbound SMS fallback.
- Automated payment gateway hosting (TMS generates the prepaid link).
- Automated refund/discount negotiations or coupon engines.
- Multi-region active-active deployment or microservices split.
- Full RBAC/SSO enterprise identity suite (minimal desk auth only in later sprint).
- Replacing the legacy TMS or courier mobile app.

## 10. Technical & Operational Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| **Double-booked courier re-attempt** | Medium | High | Persist deterministic `Idempotency-Key` before write; DB unique constraint on active action; never blind-retry without key. |
| **TMS 500s, latency & 30 req/min cap** | High | High | Token-bucket limiter, exponential backoff with jitter, dead-letter/retry queue, fallback polling. |
| **PII leakage to AI / logs** | Medium | Critical | Redaction layer strips phone/full address before Gemini calls; log formatter masks PII; automated tests. |
| **Unauthorized promises / hallucinations** | Medium | High | AI outputs structured intent only; Python policy validator + response guardrails block discount/refund language. |
| **Dropped webhooks** | High | Medium | Scheduled polling (50/page) is primary source of truth; webhooks are optimization hints only. |
| **Cost exceeding ₹10 / rescued shipment** | Medium | Medium | Lightweight Gemini model selection, deterministic fast-paths (`STOP`, templates), per-shipment token tracking. |
| **30.65% missing `preferred_language`** | High | Low | Infer initial language from city/script, dynamically switch on customer's first reply. |
| **Synthetic data vs production drift** | High | Medium | Validate live pincodes via TMS API; separate Day 1 synthetic insights from live pilot KPIs. |

---

## Completed Day 1–5 Workflows

- **Ingestion & TMS Integration (Day 2):** Paginated `GET /v1/ndr` polling (50/page), rate limiter (<=30 req/min), retries with `Retry-After`/jitter, idempotent writes, webhook receiver (`POST /api/webhooks/tms`).
- **AI Conversation Agent (Day 3):** PII-redacted Gemini structured extraction across English/Hinglish/Hindi/Tamil, explicit 10-state machine, safety fast-paths (`STOP`, abuse, prompt injection, no-promise), mandatory read-back confirmation, 300-conversation eval harness ([eval/results.md](../eval/results.md)).
- **Write-Back, Timeline & Safety (Day 4):** `ActionOrchestrator` validating dates (IST, no Sunday), pincode serviceability, confirmation, opt-out, takeover; append-only PII-free `shipment_timeline`; durable single reminder; unknown-outcome reconciliation.
- **Operations Console (Day 5):** React/Vite/TS/Tailwind console connected to `/api/ops/*` with live Overview, filterable/paginated NDR Shipments, AWB Detail view, WhatsApp-style Conversation Workspace (with human takeover/resume & operator messaging), and explicit Metric Definitions separating scheduled reattempts from verified deliveries.
