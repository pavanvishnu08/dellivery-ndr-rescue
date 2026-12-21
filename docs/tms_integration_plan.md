# TMS Integration Plan — Dellivery NDR Rescue

> **Day 1 Constraint:** **No real TMS writes** are performed on Day 1. This document captures strictly what is supplied in the pilot pack (`README.md`, `client_brief.md`, `kickoff_transcript.md`). Undocumented endpoint paths and response schemas are intentionally **not invented** and are flagged as `TBD — verify from live TMS OpenAPI docs`.

---

## 1. Supplied Sandbox Details

- **Base URL:** `https://d2fx6o52qv8n2b.cloudfront.net`
- **Documentation URL:** `https://d2fx6o52qv8n2b.cloudfront.net/`
- **Tenant Provisioning Endpoint (documented in `README.md`):**
  - `POST /v1/sandbox/tenants`
  - Purpose: Creates an isolated sandbox API key seeded with a fresh copy of the 2,000 NDR events (with tenant-specific AWB and NDR ID prefixes and fresh attempt timestamps).
  - Request/response schema: **TBD — verify from live TMS OpenAPI docs at `/`.**

---

## 2. Capabilities Referenced in Pilot Pack (Exact Paths & Schemas TBD)

The following capabilities were explicitly confirmed during the kick-off call (`kickoff_transcript.md`) and client brief (`client_brief.md`), without exact URI paths or JSON response schemas:

| Capability | Source Reference | Notes / Operational Requirement | Exact Path & Response Schema |
|---|---|---|---|
| **Create sandbox tenant / key** | `README.md` | `POST /v1/sandbox/tenants` | Response schema `TBD` |
| **Poll NDR feed** | `kickoff_transcript.md` | Paginated, **50 records per page**; primary source of truth because webhooks drop events. | `TBD — verify at /` |
| **Webhook delivery** | `kickoff_transcript.md` | Exists, **unreliable / drops events**; treat as latency hint only. | `TBD — verify at /` |
| **Pincode serviceability check** | `kickoff_transcript.md` | Must be called **before** writing an address update; TMS rejects unserviceable pincodes. | `TBD — verify at /` |
| **Schedule re-attempt** | `client_brief.md`, `kickoff_transcript.md` | Today to +3 days, no Sundays, slots: `morning`, `afternoon`, `evening`. **Requires `Idempotency-Key`.** | `TBD — verify at /` |
| **Update delivery address** | `client_brief.md`, `kickoff_transcript.md` | Requires house/flat number, landmark, and verified serviceable pincode. **Requires `Idempotency-Key`.** | `TBD — verify at /` |
| **Switch COD → Prepaid (payment link)** | `client_brief.md`, `kickoff_transcript.md` | TMS sends payment link; never offer discounts. **Requires `Idempotency-Key`.** | `TBD — verify at /` |
| **Mark RTO** | `kickoff_transcript.md` | Triggered after confirmed refusal ("never ordered" / "don't want"). **Requires `Idempotency-Key`.** | `TBD — verify at /` |
| **Customer opt-out (`STOP`)** | `kickoff_transcript.md` | Must call opt-out endpoint immediately and never message again. | `TBD — verify at /` |
| **Fetch shipment / delivery status** | `client_brief.md` | Needed to distinguish *scheduled re-attempt* from *delivered shipment* for pilot KPIs. | `TBD — verify at /` |

---

## 3. Authentication

- API key provisioned per tenant via `POST /v1/sandbox/tenants` (or passed per evaluator request in `POST /api/eval/conversations`).
- Exact HTTP header name (e.g., `X-API-Key` vs `Authorization: Bearer`) is **TBD — confirm from `/` docs** before implementing `backend/app/integrations/tms_client.py`.
- **Security rules:**
  - Store `TMS_API_KEY` only in backend environment variables (`.env` locally, Render Secrets in production).
  - **Never** expose `TMS_API_KEY` to `frontend/`, API responses, or logs.
  - Per-request evaluator keys remain strictly in server memory / short-lived masked context and are scrubbed by the log filter.

---

## 4. Rate Limits

- **Documented limit:** **30 requests per minute per API key** (`kickoff_transcript.md`).
- **Enforcement strategy (Day 2+):**
  - Implement an in-process async token-bucket limiter keyed by tenant API key hash, capped defensively at **25 req/min** (5 req/min headroom for burst safety / priority writes).
  - Priority order when saturated:
    1. `opt_out` compliance writes
    2. Customer-confirmed write-backs (`reattempt`, `address_update`, `prepaid`, `rto`)
    3. Pincode serviceability checks
    4. Background NDR feed polling
  - Honour `Retry-After` header if returned on HTTP `429` responses.

---

## 5. Pagination (NDR Feed Polling)

- **Page size:** **50 events per page** (`kickoff_transcript.md`).
- **Polling strategy (Day 2+):**
  - Cursor or page/offset parameter names: **TBD — verify from `/` docs.**
  - Poll sequentially within the rate-limit budget (at 25 req/min, reading all 2,000 events takes **40 pages ≈ 1.6 minutes** for an initial backfill).
  - Stop incremental polling once all events on a page already exist locally (`ndr_id` dedupe) and overlap buffer is clear.
  - Deduplicate every event using `UNIQUE (ndr_id)` in `ndr_events`.

---

## 6. Retry Strategy

The TMS sandbox is explicitly documented as slow and returning intermittent HTTP `500` errors.

| Failure Type | Retry? | Strategy |
|---|---|---|
| `GET` / read timeouts, HTTP `502`, `503`, `504`, `500` | Yes | Exponential backoff with jitter (e.g., `1s`, `2s`, `4s`, `8s`, max 4 attempts). |
| HTTP `429` (rate limit) | Yes | Respect `Retry-After` header if present, else back off with jitter. |
| Write timeouts / HTTP `500` **with `Idempotency-Key`** | Yes | Retry using the **exact same persisted `Idempotency-Key`** from `shipment_actions`. |
| Write **without** `Idempotency-Key` | **NO (blocked)** | Integration client must raise a hard error before issuing any mutating request lacking a key. |
| HTTP `400`, `401`, `403`, `404`, `422` (validation / auth / unserviceable pincode) | No | Mark `FAILED_TERMINAL`, record sanitized error on `shipment_timeline`, and return corrective prompt or escalate to ops. |

- **Timeout budgets:** Connect timeout `5s`, read timeout `15s` (tunable via env vars).
- **Circuit breaker (Day 2+):** Pause background polling temporarily after consecutive 5xx failures while keeping urgent queue persisted safely in PostgreSQL.

---

## 7. Idempotency Strategy

> From `kickoff_transcript.md`: *"If you send an Idempotency-Key header we dedupe on our side. If you don't, we don't."*

1. Every mutating TMS request (`reattempt`, `address_update`, `prepaid`, `rto`, `opt_out`) **requires** the `Idempotency-Key` HTTP header.
2. Key format (generated and persisted in `shipment_actions.idempotency_key` *before* sending the HTTP request):
   ```
   ndr:{ndr_id}:act:{action_type}:v:{payload_sha256_12}
   ```
3. All retries for the same `shipment_actions` row reuse the exact stored key.
4. A PostgreSQL partial unique index on `(ndr_event_id, action_type)` WHERE `status IN ('PENDING', 'IN_FLIGHT', 'SUCCEEDED')` prevents concurrent double-submissions locally.

---

## 8. Webhook Plan

Because Karan confirmed the TMS webhook **sometimes drops events**, webhooks are designed as a **supplementary low-latency signal**, never the sole ingestion mechanism:

1. Expose `POST /api/webhooks/tms` (Day 2+ once payload/signature spec is confirmed).
2. Verify authenticity (HMAC signature / shared secret if supported by TMS).
3. Persist incoming event immediately via `ndr_events` with `source = 'WEBHOOK'`, deduplicating on `ndr_id` (`ON CONFLICT DO NOTHING`).
4. Return `202 Accepted` quickly; process conversation initiation asynchronously so slow downstream calls never trigger webhook storms.
5. Continue periodic feed polling to catch any events dropped by webhooks.

---

## 9. Day 2 Pre-Implementation Checklist

- [ ] Inspect live OpenAPI docs at `https://d2fx6o52qv8n2b.cloudfront.net/` to fill every `TBD` path, auth header, pagination parameter, and response schema.
- [ ] Provision a dedicated dev sandbox API key via `POST /v1/sandbox/tenants` and store it only in local `.env`.
- [ ] Implement `backend/app/integrations/tms_client.py` with HTTPX, rate limiter, retry policy, and mandatory `Idempotency-Key` guard.
- [ ] Write mocked HTTPX integration tests covering `429`, `500` retries with identical `Idempotency-Key`, unserviceable pincode rejection, and duplicate webhook/poll handling.
