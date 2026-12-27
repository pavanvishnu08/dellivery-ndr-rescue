# Week-One Controlled Pilot Rollout Plan — Dellivery NDR Rescue

> **Principle:** No fully autonomous rollout without human oversight, daily reconciliation, and clear rollback triggers.

---

## 1. Controlled Pilot Cohort
- **Scope:** Start with **2 pilot D2C brands** (e.g., `boAt`, `Bewakoof`) in **2 cities** (1 English/Hinglish metro such as Bengaluru/Mumbai + 1 Hindi/Tamil city), capped at **10–15% of daily COD NDR volume** (max ~100–150 NDRs/day).
- **Channel:** Approved sandbox/staging chat adapter with **Gurugram NDR desk lead (Fatima)** overseeing every escalated and `unknown` queue item.
- **Prerequisites before Day 1 launch:** Live `GEMINI_API_KEY`, persistent managed PostgreSQL (non-expiring plan), Ops Console authentication/RBAC enabled, live `GET /v1/pincodes` sanity check, and verified TMS `Idempotency-Key` behaviour.

## 2. Baseline RTO Measurement
- Freeze a **4-week pre-pilot baseline** for the exact same brands, cities, and payment mode (`COD`):
  - Baseline RTO rate (brief reports 31% across pilot brands).
  - Baseline desk phone reach rate (~35%) and median resolution time.
  - Baseline attempt-1 vs attempt-2 failure split.
- Report pilot outcomes alongside a holdout control group where possible.

## 3. Eligible NDR Reasons
| Phase | Eligible Reasons | Policy |
|---|---|---|
| **Days 1–3** | `CUSTOMER_NOT_REACHABLE`, `FUTURE_DELIVERY_REQUESTED` | Lowest risk; reschedule only with explicit confirmation. |
| **Days 4–5** | Add `ADDRESS_ISSUE` (with live pincode check) and `COD_NOT_READY` | Gate address updates on `valid=true & serviceable=true`. |
| **Days 6–7** | Add `CUSTOMER_REFUSED` (polite confirmation before RTO) | Strict no-pressure, zero-discount policy. |

*`STOP` / opt-out, abuse, and prompt injection guardrails are active from Hour 0 across all reasons.*

## 4. Human Escalation Rules
- **Immediate takeover queue:**
  - Customer requests a human agent.
  - No reply after **1 automated reminder** (never send a 2nd).
  - Abusive or angry messages (closed politely, flagged for optional desk review).
  - Repeated low-confidence/unclear turns (≥2 consecutive clarifications).
  - Any `failed` or unresolved `unknown` TMS write action.

## 5. Daily Monitoring & Operational Cadence
- **Morning check (09:30 IST):** Review overnight NDR poll lag, TMS 429/5xx rate, `unknown` action queue, and `customer_opt_outs` sync status (`tms_synced=false`).
- **Midday check (14:00 IST):** Inspect sampled multilingual transcripts (English, Hinglish, Hindi, Tamil) for tone, hallucinated promises, or missed slots.
- **End-of-day check (19:00 IST):** Reconcile all scheduled reattempts against TMS feed, verify zero duplicate courier runs, log daily AI/messaging spend.

## 6. Tracking Areas
- **Customer opt-out tracking:** Every `STOP`/variant must show `tms_synced=true`; alert immediately if any `tms_synced=false` row persists >15 minutes or if any post-opt-out message ever fires (zero-tolerance).
- **AI outcome review:** Daily human audit of 20 random conversations (5 per language) checking intent, extracted fields, confirmation accuracy, and zero unauthorized promises.
- **TMS reconciliation:** Sweep all `shipment_actions.status = 'unknown'` against `GET /v1/shipments/{awb}` timeline twice daily; never issue new keys for the same logical action.
- **Cost tracking:** Monitor `ai_usage_logs` (`prompt_tokens`, `completion_tokens`, `estimated_cost_inr`), actual WhatsApp/channel charges, and hosting cost divided strictly by **verified delivered rescues**.

## 7. Week-One Success Criteria (Go / Expand Gate)
- Zero double-booked courier re-attempts.
- Zero post-opt-out messages and zero PII leaks in AI logs.
- Zero unauthorized discount/refund promises.
- ≥95% of eligible NDRs contacted within 30 minutes.
- ≥90% agreement between audited transcripts and executed TMS actions.
- All `unknown` actions reconciled within 4 hours.
- Measurable baseline established for **actual** reattempt delivery rate and **actual** cost per rescued shipment (moving toward <₹10).

## 8. Rollback Conditions (Immediate Pause to Manual Desk)
Trigger kill-switch (`pilot_enabled = false` per brand or disable outreach worker) immediately if ANY of the following occur:
1. **≥1** confirmed double-booked courier re-attempt.
2. **≥1** outbound message sent after a recorded `STOP` opt-out.
3. **≥1** unauthorized discount, refund, or free-delivery promise sent to a customer.
4. **≥1** confirmed PII leak (phone number or full address) in external AI logs.
5. TMS 5xx / timeout error rate exceeds **25%** for >15 consecutive minutes or `unknown` actions exceed **10%** of writes.
6. Incorrect TMS action rate exceeds **2%** in daily transcript audit.
