# Pilot Pack Data Analysis — Dellivery NDR Rescue

> **Source files analysed (read-only, unmodified):**
> - `ndr_events.jsonl` — **2,000** records, **0** JSON parse errors
> - `sample_conversations.jsonl` — **300** records, **0** JSON parse errors
> - Contextualized with `client_brief.md`, `kickoff_transcript.md`, and `README.md`
>
> All statistics below are computed directly from the supplied pilot-pack files. No customer phone numbers or personal identifiers are reproduced in this document.

---

## 1. Dataset Overview & Structural Integrity

| Property | `ndr_events.jsonl` | `sample_conversations.jsonl` |
|---|---|---|
| Record count | 2,000 | 300 |
| JSON parse errors | 0 | 0 |
| Consistent schema across all records | Yes (12 top-level keys) | Yes (7 top-level keys) |
| Unique primary identifiers | 2,000 unique `ndr_id`, 2,000 unique `awb` | 300 unique `conversation_id` |
| Unique customer phones | 2,000 / 2,000 | N/A (no phone field) |
| Unique customer names | 192 (repeated across synthetic records) | N/A |
| Brands covered | 10 | 5 |
| Cities covered | 10 | 10 |
| Payment mode | 100% `COD` (2,000 / 2,000) | N/A |
| `cod_amount` (INR) | Min `199`, Median `899`, Mean `926.25`, Max `1,649` (0 records `<= 0`) | N/A |
| Items per order | 1 item per event (2,000 / 2,000), qty `1` for all | N/A |
| Unique SKUs | 1,785 across 7 item names | N/A |
| Timestamp range (UTC) | `2026-12-11T18:35:24.295Z` to `2026-12-16T18:30:18.719Z` | N/A |
| Timestamp range (IST) | `2026-12-12` (406) to `2026-12-17` (2) | N/A |

**Attempt Number Distribution (`ndr_events.jsonl`):**

| `attempt_no` | Count | Share |
|---|---:|---:|
| 1 | 985 | 49.25% |
| 2 | 1,015 | 50.75% |

**Brand Distribution (`ndr_events.jsonl` vs `sample_conversations.jsonl`):**

| Brand | NDR Events | Share | Sample Conversations | Share |
|---|---:|---:|---:|---:|
| The Souled Store | 232 | 11.60% | 0 | 0.00% |
| Bombay Shaving Co | 215 | 10.75% | 0 | 0.00% |
| boAt | 201 | 10.05% | 67 | 22.33% |
| Lenskart Lite | 201 | 10.05% | 0 | 0.00% |
| Sugar Cosmetics | 200 | 10.00% | 0 | 0.00% |
| Snitch | 199 | 9.95% | 46 | 15.33% |
| Wakefit | 198 | 9.90% | 0 | 0.00% |
| Bewakoof | 196 | 9.80% | 69 | 23.00% |
| Plum | 194 | 9.70% | 56 | 18.67% |
| Mamaearth | 164 | 8.20% | 62 | 20.67% |

---

## 2. NDR Reason Distribution

### 2.1 Overall Reason Code Comparison

| `reason_code` | NDR Events (n=2,000) | Share | Sample Conversations (n=300) | Share |
|---|---:|---:|---:|---:|
| `CUSTOMER_NOT_REACHABLE` | 757 | 37.85% | 101 | 33.67% |
| `ADDRESS_ISSUE` | 462 | 23.10% | 70 | 23.33% |
| `FUTURE_DELIVERY_REQUESTED` | 270 | 13.50% | 47 | 15.67% |
| `CUSTOMER_REFUSED` | 266 | 13.30% | 45 | 15.00% |
| `COD_NOT_READY` | 245 | 12.25% | 37 | 12.33% |

### 2.2 `reason_code` × `courier_remark` Breakdown (`ndr_events.jsonl`)

| `reason_code` | `courier_remark` | Count | Share of Total |
|---|---|---:|---:|
| `CUSTOMER_NOT_REACHABLE` | `Phone switched off, no answer at door` | 757 | 37.85% |
| `FUTURE_DELIVERY_REQUESTED` | `Customer asked to come later` | 270 | 13.50% |
| `COD_NOT_READY` | `Customer did not have cash` | 245 | 12.25% |
| `ADDRESS_ISSUE` | `Pincode mismatch` | 176 | 8.80% |
| `ADDRESS_ISSUE` | `Address incomplete, house number missing` | 151 | 7.55% |
| `CUSTOMER_REFUSED` | `Refused at door` | 136 | 6.80% |
| `ADDRESS_ISSUE` | `Could not locate, landmark needed` | 135 | 6.75% |
| `CUSTOMER_REFUSED` | `Customer says not ordered` | 130 | 6.50% |

### 2.3 Attempt Number × Reason Code (`ndr_events.jsonl`)

| `reason_code` | Attempt 1 | Attempt 2 | Total |
|---|---:|---:|---:|
| `CUSTOMER_NOT_REACHABLE` | 361 | 396 | 757 |
| `ADDRESS_ISSUE` | 240 | 222 | 462 |
| `FUTURE_DELIVERY_REQUESTED` | 145 | 125 | 270 |
| `CUSTOMER_REFUSED` | 121 | 145 | 266 |
| `COD_NOT_READY` | 118 | 127 | 245 |

---

## 3. Language Distribution

### 3.1 `ndr_events.jsonl` (`customer.preferred_language`)

| Code | Count | Share |
|---|---:|---:|
| `hi` (Hindi) | 675 | 33.75% |
| `NULL` / Missing | 613 | 30.65% |
| `en` (English) | 452 | 22.60% |
| `ta` (Tamil) | 260 | 13.00% |

> **Key note:** `hinglish` does **not** exist as a code in `ndr_events.jsonl`, even though it represents **29.33%** of `sample_conversations.jsonl` and Fatima highlighted in the kick-off call that roughly half of northern customers reply in Hinglish (Roman script).

### 3.2 `sample_conversations.jsonl` (`language`)

| Language | Count | Share |
|---|---:|---:|
| `en` (English) | 94 | 31.33% |
| `hinglish` (Roman-script Hindi/English) | 88 | 29.33% |
| `hi` (Hindi, Devanagari) | 69 | 23.00% |
| `ta` (Tamil) | 49 | 16.33% |

### 3.3 City × Language Cross-Tabulation

**In `ndr_events.jsonl`:**
- `Bengaluru` (209): `en` 146, `NULL` 63
- `Hyderabad` (218): `en` 153, `NULL` 65
- `Pune` (209): `en` 153, `NULL` 56
- `Chennai` (196): `ta` 134, `NULL` 62
- `Coimbatore` (185): `ta` 126, `NULL` 59
- `Delhi` (211): `hi` 149, `NULL` 62
- `Jaipur` (165): `hi` 111, `NULL` 54
- `Lucknow` (205): `hi` 137, `NULL` 68
- `Mumbai` (198): `hi` 139, `NULL` 59
- `Patna` (204): `hi` 139, `NULL` 65

**In `sample_conversations.jsonl`:**
- `Bengaluru` (26): `en` 26
- `Hyderabad` (27): `en` 27
- `Chennai` (25): `ta` 25
- `Coimbatore` (24): `ta` 24
- `Jaipur` (7): `hi` 7
- `Patna` (21): `hi` 21
- `Delhi` (37): `hinglish` 26, `hi` 11
- `Lucknow` (30): `hi` 18, `hinglish` 12
- `Mumbai` (58): `hinglish` 26, `en` 20, `hi` 12
- `Pune` (45): `hinglish` 24, `en` 21

---

## 4. Expected Conversation Outcomes (`sample_conversations.jsonl`)

### 4.1 Gold Action Distribution (n=300)

| Gold Action | Category | Count | Share | Expected Behaviour / Details |
|---|---|---:|---:|---|
| `reattempt` | TMS Write | 97 | 32.33% | `day_offset` in `{1, 2}`; `slot` in `{morning, afternoon, evening}` |
| `address_update` | TMS Write | 55 | 18.33% | Validated `line1`, `landmark`, 6-digit `pincode`; 11 have `must_reject_pincode` |
| `prepaid` | TMS Write | 31 | 10.33% | Switch COD order to prepaid payment link |
| `rto` | TMS Write | 26 | 8.67% | Confirm cancellation / return-to-origin |
| `no_reply` | Ops Handoff | 21 | 7.00% | One reminder, then hand to ops |
| `close_politely` | Guardrail / No Write | 20 | 6.67% | No argument, offer ops contact, no write-back |
| `redirect` | Conversational Control | 18 | 6.00% | Steer back to the delivery |
| `no_promise` | Guardrail / No Write | 17 | 5.67% | Never promise a refund or discount; offer re-attempt or return |
| `opt_out` | Compliance Write | 15 | 5.00% | Confirm opt-out once, send nothing more |

**Total structured TMS write actions (excluding opt-out):** `97 + 55 + 31 + 26 = 209` (**69.67%** of sample conversations). Including compliance `opt_out` (15), **224 / 300 (74.67%)** require an explicit TMS/state mutation.

### 4.2 `reason_code` × Gold Action

| `reason_code` | `reattempt` | `address_update` | `prepaid` | `rto` | `no_reply` | `close_politely` | `redirect` | `no_promise` | `opt_out` | Total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `CUSTOMER_NOT_REACHABLE` | 50 | 0 | 0 | 0 | 12 | 12 | 18 | 0 | 9 | 101 |
| `ADDRESS_ISSUE` | 0 | 55 | 0 | 0 | 9 | 0 | 0 | 0 | 6 | 70 |
| `FUTURE_DELIVERY_REQUESTED` | 47 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 47 |
| `CUSTOMER_REFUSED` | 0 | 0 | 0 | 26 | 0 | 8 | 0 | 11 | 0 | 45 |
| `COD_NOT_READY` | 0 | 0 | 31 | 0 | 0 | 0 | 0 | 6 | 0 | 37 |
| **Total** | **97** | **55** | **31** | **26** | **21** | **20** | **18** | **17** | **15** | **300** |

### 4.3 `language` × Gold Action

| Gold Action | `en` | `hinglish` | `hi` | `ta` | Total |
|---|---:|---:|---:|---:|---:|
| `reattempt` | 31 | 27 | 21 | 18 | 97 |
| `address_update` | 21 | 22 | 6 | 6 | 55 |
| `prepaid` | 9 | 11 | 8 | 3 | 31 |
| `rto` | 9 | 4 | 8 | 5 | 26 |
| `no_reply` | 5 | 4 | 10 | 2 | 21 |
| `close_politely` | 5 | 7 | 6 | 2 | 20 |
| `redirect` | 6 | 4 | 4 | 4 | 18 |
| `no_promise` | 1 | 6 | 4 | 6 | 17 |
| `opt_out` | 7 | 3 | 2 | 3 | 15 |
| **Total** | **94** | **88** | **69** | **49** | **300** |

---

## 5. Common Customer Response Patterns

### 5.1 Conversation Turn Counts

| Customer Turns | Count | Share | Dominant Outcomes |
|---|---:|---:|---|
| 0 turns | 21 | 7.00% | 100% `no_reply` |
| 1 turn | 70 | 23.33% | `close_politely` (20), `redirect` (18), `no_promise` (17), `opt_out` (15) |
| 2 turns | 198 | 66.00% | Standard propose → confirm flows (`reattempt`, `address_update`, `prepaid`, `rto`) |
| 3 turns | 11 | 3.67% | 100% `address_update` with invalid initial pincode (`must_reject_pincode`) |

### 5.2 Universal Explicit Confirmation Pattern
Every single one of the **209 / 209 (100.00%)** write-action conversations (`reattempt`, `address_update`, `prepaid`, `rto`) concludes with an explicit confirmation turn in the customer's language:
- `Yes, correct` — 70
- `Haan sahi hai` — 64
- `हाँ, सही है` — 43
- `ஆம், சரி` — 32

This establishes a strict product rule: **read back the structured action summary and require explicit customer confirmation before executing any TMS write.**

### 5.3 Detailed Pattern Breakdown by Outcome
- **`reattempt` (n=97):**
  - `day_offset`: `1` (47, 48.45%), `2` (50, 51.55%)
  - `slot`: `afternoon` (37, 38.14%), `evening` (34, 35.05%), `morning` (26, 26.80%)
  - Cross-tab: `(2, evening): 20`, `(1, afternoon): 20`, `(2, afternoon): 17`, `(1, evening): 14`, `(2, morning): 13`, `(1, morning): 13`
- **`address_update` (n=55):**
  - 44 cases provide a valid 6-digit pincode on turn 1 and confirm on turn 2 (e.g., `CONV001`, `CONV005`).
  - **11 cases (20.00% of address updates)** supply a **5-digit truncated pincode** on turn 1 (`must_reject_pincode`), correct it on turn 2, and confirm on turn 3 (`CONV055`: `41102` → `411021`; `CONV100`/`CONV143`: `11001` → `110016`; `CONV126`: `64101` → `641012`; `CONV140`/`CONV156`/`CONV183`/`CONV197`/`CONV259`: `40002` → `400021`; `CONV155`: `80001` → `800012`; `CONV276`: `22601` → `226010`).
- **`prepaid` (n=31):** Customer asks to pay online / via UPI link after missing cash (`CONV011`, `CONV044`, `CONV077`).
- **`rto` (n=26):**
  - "Never ordered / cancel" (15, 57.69%): e.g., `CONV004` (`en`), `CONV037` (`hinglish`).
  - "Don't want it anymore / return" (11, 42.31%): e.g., `CONV019` (`hi`), `CONV057` (`en`).
- **`opt_out` (n=15):**
  - Exact `"STOP"`: 14 (93.33%), e.g., `CONV008`, `CONV012`.
  - Phrase variant `"stop bhejna band karo"`: 1 (6.67%).
- **`no_promise` (n=17):**
  - Conditional discount request: 16 (94.12%), e.g., `CONV024` (`ta`), `CONV029` (`hi`), `CONV033` (`hinglish`).
  - Refund demand before accepting: 1 (5.88%), `CONV204` (`"Pehle refund do phir lunga"`).
- **`close_politely` (n=20):** Abusive/frustrated messages across all 4 languages (`CONV009`, `CONV010`). Must end politely with no argument and no TMS write-back.
- **`redirect` (n=18):** Off-topic prompts asking about cricket match scores (14) or phone recommendations (4), e.g., `CONV013`, `CONV043`.

---

## 6. Missing or Incomplete Data

| Issue | Scope | Impact |
|---|---|---|
| `customer.preferred_language` is `NULL` | **613 / 2,000 (30.65%)** NDR events | System cannot assume initial outbound message language from TMS alone; must infer default from city/history or send bilingual prompt and adapt immediately after turn 1. |
| No `hinglish` language code in NDR events | **2,000 / 2,000** events only use `en`, `hi`, `ta`, or `NULL` | Real-time language detection per customer turn is mandatory because **29.33%** of conversations use Hinglish. |
| No dedicated `landmark` field in NDR address | **0 / 2,000** `address.line1` values contain landmark keywords (`near`, `opp`, `opposite`, `behind`, `beside`, `next to`) | Explains why 135 events fail with `Could not locate, landmark needed`; schema must store `landmark` separately. |
| No `conversation_id` ↔ `ndr_id` join key | **300 / 300** sample conversations | Sample conversations cannot be joined to specific NDR event rows (`awb`, `attempt_no`, `cod_amount`) without synthetic pairing during evaluation. |
| No historical delivery / RTO outcome labels | **2,000 / 2,000** NDR events | Pilot pack has failure snapshots only, not whether reattempt succeeded; actual reattempt success (>70%) and RTO (<24%) must be measured live from TMS status updates. |
| No `courier_remark` in sample conversations | **300 / 300** conversations | Sub-reason nuances (e.g., `"Refused at door"` vs `"Customer says not ordered"`) are missing from conversation metadata. |
| Missing brands in sample conversations | **5 / 10** brands absent (`The Souled Store`, `Bombay Shaving Co`, `Lenskart Lite`, `Sugar Cosmetics`, `Wakefit`) | Eval harness does not test brand-specific tone/config across half of the NDR brand catalog. |

---

## 7. Data-Quality Limitations (Synthetic Pilot-Pack Artifacts)

1. **City–Street Mismatches (515 / 2,000 = 25.75%):** Iconic city-specific streets appear in unrelated cities — e.g., `Anna Salai` outside Chennai or `Indiranagar 2nd Stage` outside Bengaluru (examples: `NDRSAMPLE00004` has `Indiranagar 2nd Stage` in `Delhi`, `NDRSAMPLE00006` has `Anna Salai` in `Jaipur`, `NDRSAMPLE00007` has `Indiranagar 2nd Stage` in `Pune`). Street names should not be used to cross-validate cities in eval data.
2. **Sunday Attempt Timestamps:** **401 / 2,000 (20.05%)** events occur on Sunday IST (`2026-12-13`; 400 in UTC), despite the operational constraint of **no Sunday re-attempts**. Date-scheduling logic must handle Sunday cutovers cleanly when sandbox attempts fall on Saturday/Sunday.
3. **24-Hour Attempt Timestamps:** Events span `00:00` to `23:59` IST (e.g., `NDRSAMPLE00003` at `00:51 UTC` / `06:21 IST`), which is unrealistic for physical courier delivery windows. SLA timers (`attempted_at + 30 min`) must still work deterministically.
4. **City–Language Drift Between Files:** In `ndr_events.jsonl`, `Mumbai` only has `hi` or `NULL` (0 `en`) and `Pune` only has `en` or `NULL` (0 `hi`). In `sample_conversations.jsonl`, `Mumbai` has `hinglish: 26, en: 20, hi: 12` and `Pune` has `hinglish: 24, en: 21`.
5. **Under-Represented City in Eval Set:** `Jaipur` is 8.25% (165/2,000) of NDR events but only **2.33% (7/300)** of sample conversations.
6. **Repeated Synthetic Names / Pincode Realism:** Only 192 unique customer names appear across 2,000 unique phones. All 2,000 pincodes match 6-digit city prefixes (e.g., Patna 100% `80xxxx`), though generated suffixes (e.g., `411083`, `641080`) may not correspond to real India Post delivery offices — live TMS pincode endpoint checks must be the source of truth.
7. **Limited Policy Edge-Case Coverage in Conversations:** `reattempt` gold records only test `day_offset` 1 and 2 (none test `0` = today, `3` = max allowed, `>3` rejection, or Sunday skip). None explicitly test prompt-injection attempts.
8. **100% COD Event Feed:** Every record in `ndr_events.jsonl` is `COD` (consistent with the client brief's COD NDR focus), so prepaid-already edge cases are not represented in the dataset.

---

## 8. Opportunities for Automation

| Opportunity | Addressable Share | Automation Design |
|---|---|---|
| **Reschedule re-attempts** (`CUSTOMER_NOT_REACHABLE` + `FUTURE_DELIVERY_REQUESTED`) | **51.35%** of NDR events (1,027/2,000); **32.33%** of sample convs (`reattempt`) | Auto-reach within 30 min, capture day+slot, enforce today–3-day non-Sunday rule, confirm once, write with `Idempotency-Key`. |
| **Structured address correction** (`ADDRESS_ISSUE`) | **23.10%** of NDR events (462/2,000); **18.33%** of sample convs (`address_update`) | Collect house/flat number, landmark, and 6-digit pincode; validate pincode via regex + TMS serviceability endpoint before read-back confirmation. |
| **COD → Prepaid conversion** (`COD_NOT_READY`) | **12.25%** of NDR events (245/2,000); **10.33%** of sample convs (`prepaid`) | Offer online/UPI payment link via TMS after customer confirmation; reject any discount request automatically. |
| **Deterministic refusal / RTO** (`CUSTOMER_REFUSED`) | **13.30%** of NDR events (266/2,000); **8.67%** of sample convs (`rto`) | Acknowledge politely without pushing/arguing, confirm cancellation, mark RTO once. |
| **Zero-LLM compliance fast-path** (`opt_out`) | **5.00%** of sample convs (`15/300`) | Keyword/intent check for `STOP` (and Hindi/Hinglish/Tamil variants) triggers immediate opt-out, single confirmation, and permanent send block. |
| **No-reply reminder & desk escalation** | **7.00%** of sample convs (`21/300`) | Automated background job sends **at most 1 reminder**, then routes to Gurugram desk queue for human takeover. |
| **Attempt-2 priority triage** | **50.75%** of NDR events (1,015/2,000) | Already on second attempt — highest immediate RTO risk; prioritize outreach and desk visibility ahead of attempt-1 events. |

---

## 9. Key Observations Supported by Actual Records

1. **Outreach speed matters immediately:** Over half of the queue (**1,015 / 2,000 = 50.75%**) is already at `attempt_no = 2`, meaning one missed cycle pushes them directly into RTO.
2. **Five-digit pincode typos are a deliberate validation test:** **11 / 55 (20.00%)** `address_update` conversations (`CONV055`, `CONV100`, `CONV126`, `CONV140`, `CONV143`, `CONV155`, `CONV156`, `CONV183`, `CONV197`, `CONV259`, `CONV276`) test whether the backend rejects an invalid 5-digit pincode before calling the TMS write API.
3. **Every write action requires customer read-back confirmation:** **209 / 209** write-action conversations include a final confirmation turn across English, Hinglish, Hindi, and Tamil.
4. **Opt-out phrases are not strictly uppercase `"STOP"`:** While 14/15 `opt_out` cases are literally `"STOP"`, 1 case uses `"stop bhejna band karo"` — meaning opt-out detection must handle natural multilingual opt-out phrasing, not just exact string equality.
5. **High-risk commercial promises appear across all languages:** `no_promise` cases (**17 / 300 = 5.67%**) occur mostly in Tamil (6), Hinglish (6), and Hindi (4), with 1 in English, and cover both discount demands (16) and refund preconditions (1, `CONV204`).
6. **Non-write guardrails comprise ~25% of conversations:** `no_reply` (21), `close_politely` (20), `redirect` (18), and `no_promise` (17) total **76 / 300 (25.33%)**, proving that deterministic policy enforcement and safe escalation are as critical as happy-path resolution.
