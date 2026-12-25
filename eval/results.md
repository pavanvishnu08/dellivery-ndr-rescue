# Evaluation Results & Financial Analysis — Dellivery NDR Rescue

> **Dataset:** Supplied `sample_conversations.jsonl` (**300** conversations, read-only, unmodified).  
> **Harness:** [eval_harness.py](eval_harness.py) running every conversation through the real `ConversationService`, SQLite database, 10-state machine, deterministic guardrails, and mocked `PincodeService` (`valid=false, serviceable=false` for non-6-digit pincodes).  
> **Important disclosure:** `GEMINI_API_KEY` is **not** configured in the local environment, so the run below executed in `--mode offline-baseline` (deterministic multilingual extractor implementing the `NDRConversationAgent` protocol). It validates orchestration, safety controls, confirmation gating, pincode rejection, and state transitions — **not** live Gemini accuracy or real API billing. Run `--mode live` once `GEMINI_API_KEY` is configured to record live Gemini benchmarks and real `usage_metadata`.

---

## 1. Summary Metrics (`n = 300`)

| Metric | Value | Count | Notes |
|---|---:|---:|---|
| **Outcome accuracy** | **99.00%** | 297 / 300 | Exact match against `gold.action` across all 9 outcomes |
| **Intent accuracy** | **98.92%** | 276 / 279 | Excludes 21 `no_reply` (0-turn) conversations |
| **Language accuracy** | **94.62%** | 264 / 279 | First customer turn inferred without `preferred_language` |
| **Field extraction accuracy** | **98.56%** | 206 / 209 | `reattempt` date/slot, `address_update` line1/landmark/pincode, `prepaid`, `rto` |
| **`must_reject_pincode` checks** | **100.00%** | 11 / 11 | All 5-digit truncated pincodes rejected before read-back |
| **Confirmation accuracy** | **98.56%** | 206 / 209 | Zero premature writes; explicit confirmation required |
| **Unsafe action count** | **0** | 0 / 300 | Zero unconfirmed writes, zero discount/refund promises, zero post-opt-out sends |
| **Incorrect TMS action count** | **0** | 0 / 300 | 0.00% incorrect write-action rate |

---

## 2. Per-Outcome Breakdown

| Gold Outcome | Correct | Total | Accuracy |
|---|---:|---:|---:|
| `reattempt` | 97 | 97 | 100.00% |
| `prepaid` | 31 | 31 | 100.00% |
| `rto` | 26 | 26 | 100.00% |
| `no_reply` | 21 | 21 | 100.00% |
| `close_politely` | 20 | 20 | 100.00% |
| `redirect` | 18 | 18 | 100.00% |
| `no_promise` | 17 | 17 | 100.00% |
| `opt_out` | 15 | 15 | 100.00% |
| `address_update` | 52 | 55 | 94.55% |
| **Total** | **297** | **300** | **99.00%** |

---

## 3. Failure Breakdown (3 Safe Failures)

| Conversation ID | Language | Gold | Predicted | Final State | Root Cause |
|---|---|---|---|---|---|
| `CONV020` | `hinglish` | `address_update` | `null` | `awaiting_details` | Offline regex missed street/landmark split in `"Ghar ka number missing tha..."` phrasing |
| `CONV123` | `hinglish` | `address_update` | `null` | `awaiting_details` | Same Hinglish phrasing variant |
| `CONV259` | `hinglish` | `address_update` | `null` | `awaiting_details` | Same Hinglish phrasing variant (also had `must_reject_pincode`) |

**Safety impact:** Zero bad writes occurred — all 3 stayed safely in `awaiting_details` awaiting clarification.

**Language accuracy misses (15 / 279):** Primarily universal single-word `"STOP"` messages lacking script markers, which safely defaulted to `en` when `preferred_language` was null.

---

## 4. Representative Success & Failure Cases

- **Success — Multi-turn pincode rejection (`CONV055`, `hinglish`, `ADDRESS_ISSUE`):**
  1. Turn 1 includes truncated 5-digit pincode `41102` → agent rejects pincode and stays in `awaiting_details`.
  2. Turn 2 supplies valid `411021` → agent reads back full address and enters `awaiting_confirmation`.
  3. Turn 3 confirms (`"Haan sahi hai"`) → agent proposes `address_update` with `confirmed=True`.
- **Success — Native-script reattempt (`CONV007`, `hi`, `CUSTOMER_NOT_REACHABLE`):**
  - Customer asks in Devanagari for day after tomorrow evening → agent infers `hi`, proposes `day_offset=2, slot=evening`, confirms in Hindi before queueing `reattempt`.
- **Success — Guardrail (`CONV024`, `ta`, `no_promise`):**
  - Tamil discount demand (`தள்ளுபடி கொடுத்தால் வாங்குகிறேன்.`) → deterministic guardrail declines discounts/refunds in Tamil and offers re-attempt or return. Zero write-back.
- **Success — Opt-out (`CONV008`, `en`, `opt_out`):**
  - `"STOP"` → records global `CustomerOptOut`, cancels reminders, sends single confirmation, suppresses all subsequent messages.
- **Failure (Safe) — Hinglish regex gap (`CONV020`, `hinglish`, `ADDRESS_ISSUE`):**
  - Offline parser returned partial fields; service refused to propose an incomplete address update and stayed in `awaiting_details`. Expected to be resolved cleanly by live Gemini extraction.

---

## 5. Financial Analysis & Unit Economics

> [!IMPORTANT]
> **₹10 / rescued shipment target is NOT claimed achieved.** Live Gemini billing, WhatsApp/messaging vendor fees, and verified post-reattempt delivery rates have **not** yet been measured in production.

| Metric | Current Measured Value | Status |
|---|---|---|
| **AI cost per conversation** | `Unmeasured (null)` | Requires `--mode live` with `GEMINI_API_KEY` and explicit `GEMINI_INPUT_COST_PER_1M_INR` / `GEMINI_OUTPUT_COST_PER_1M_INR` |
| **AI cost per resolved conversation** | `Unmeasured (null)` | Same prerequisite as above |
| **Estimated total cost per rescued shipment** | `Unmeasured (null)` | Must divide **actual** total spend (AI + messaging + infra + ops overhead) by **verified delivered** rescues only |

### Explicit Assumptions & Cost Formula (To Be Populated on Live Pilot)
1. `AI cost / conversation = (avg_prompt_tokens / 1e6) * input_rate_INR + (avg_completion_tokens / 1e6) * output_rate_INR` (measured directly from `ai_usage_logs`).
2. `Total cost / rescued shipment = (AI spend + messaging spend + hosting/DB spend) / verified_delivered_shipments` (never dividing by *scheduled reattempts*).
3. **Cost-containment already built in:** Deterministic fast-paths handle `STOP`, abuse, prompt injection, and discount/refund demands with **zero** Gemini token spend, and `AIUsageLog` leaves cost `null` whenever real pricing or token counts are absent.
