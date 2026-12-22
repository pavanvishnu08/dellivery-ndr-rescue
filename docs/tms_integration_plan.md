# TMS Integration Plan & Sandbox Reference — Dellivery NDR Rescue

> **Updated Day 2 (2026-12-22):** Verified verbatim against the official sandbox docs at `https://d2fx6o52qv8n2b.cloudfront.net/` and live read/write response probes against isolated throwaway sandbox tenants. Zero fields or response schemas are invented.

---

## 1. Authentication & Environment

- **Base URL:** `https://d2fx6o52qv8n2b.cloudfront.net`
- **Auth Header:** `Authorization: Bearer <key>`
- **Backend-Only Rule:** Store `TMS_API_KEY` only in `.env` / Render Secrets. Never expose it to `frontend/`, API responses, or logs (enforced via `SecretStr`, SHA-256 key hashing in the rate limiter, and `PIIMaskingFilter`).

| Environment Variable | Default | Purpose |
|---|---|---|
| `TMS_BASE_URL` | `https://d2fx6o52qv8n2b.cloudfront.net` | TMS API base URL |
| `TMS_API_KEY` | *(empty)* | Bearer token (backend-only) |
| `TMS_RATE_LIMIT_PER_MIN` | `25` (hard cap `30`) | Per-key sliding-window rate limit |
| `TMS_CONNECT_TIMEOUT_SECONDS` | `5.0` | HTTP connect timeout |
| `TMS_TIMEOUT_SECONDS` | `15.0` | HTTP request/read timeout |
| `TMS_MAX_RETRIES` | `3` | Max retries for 5xx / 429 / timeouts / transport errors |
| `TMS_RETRY_BASE_DELAY_SECONDS` | `0.5` | Base delay for exponential backoff with jitter |
| `TMS_WEBHOOK_URL` | *(empty)* | Public HTTPS URL for `POST /v1/webhooks` |

---

## 2. Documented Endpoints & Observed Response Schemas

| Method & Path | Request Payload | Observed Status & Response Schema |
|---|---|---|
| `POST /v1/sandbox/tenants` | `{"name": "..."}` | `201`: `{"tenant_id": str, "api_key": str, "ndr_events": int}` |
| `GET /v1/ndr?status=open\|closed&page=1&per_page=50` | — | `200`: `{"data": [NDREvent...], "page": int, "per_page": int, "total": int, "next_page": int \| null}` |
| `GET /v1/ndr?awb={awb}` | — | `200`: same page wrapper; observed extra `"status": str` on item |
| `GET /v1/shipments/{awb}` | — | `200`: `{"awb": str, "brand": str, "status": str, "payment_mode": str, "cod_amount": int, "address": {line1, city, pincode, landmark?}, "next_attempt": {date, slot} \| null, "opted_out": bool, "timeline": [{at, event, detail}]}` |
| `POST /v1/shipments/{awb}/reattempt` | `{"date": "YYYY-MM-DD", "slot": "morning\|afternoon\|evening", "note": "..."}` | `200`: `TMSWriteResponse` (`awb`, `status`, `next_attempt`, `address`, `payment_mode`, `payment_link`, `opted_out`) |
| `POST /v1/shipments/{awb}/address` | `{"line1", "landmark", "city", "pincode"}` | `200`: `TMSWriteResponse` (`address` now includes `landmark`) |
| `POST /v1/shipments/{awb}/payment-mode` | `{"mode": "prepaid"}` | `200`: `TMSWriteResponse` (`payment_link: str`) |
| `POST /v1/shipments/{awb}/rto` | `{"reason": "..."}` | `200`: `TMSWriteResponse` |
| `POST /v1/shipments/{awb}/opt-out` | `{}` | `200`: `TMSWriteResponse` (`opted_out: true`) |
| `GET /v1/pincodes/{pincode}` | — | `200`: `{"pincode": str, "valid": bool, "serviceable": bool}` (returns `200` with `false/false` on invalid 5-digit pincodes like `41102`) |
| `POST /v1/webhooks` | `{"url": "..."}` | `200`: `{"url": str}` |
| `POST /v1/sandbox/ndr` | `{"reason_code", "language", "customer_name"}` | `201`: `NDREvent` (`ndr_id`, `awb`, `brand`, `reason_code`, `courier_remark`, `attempt_no`, `attempted_at`, `payment_mode`, `cod_amount`, `customer`, `address`, `items`) |

**Observed Error Envelope:**
```json
{"error": {"code": "UNAUTHORIZED", "message": "Missing or invalid API key"}}
```
Example observed errors: `401 UNAUTHORIZED`, `404 NOT_FOUND`.

---

## 3. Pagination, Rate Limits, Retries & Error Classification

- **Pagination (`iter_ndr_pages` / `fetch_all_ndr_events`):**
  - Loops sequentially until `next_page` is `null` (never assumes page 1 contains everything).
  - Handles empty `data: []` pages safely.
  - Guards against circular `next_page` loops (`TMSPaginationError`) and non-positive values.
  - Deduplicates locally on `ndr_id` and `(shipment_id, attempt_no)`.
- **Rate Limiting (`AsyncKeyedRateLimiter`):**
  - Sliding-window per-API-key-hash limiter capped at **<= 30 req/min** (default **25 req/min** safety margin).
  - Raw API keys are SHA-256 hashed before entering limiter memory.
- **Retry Policy:**
  - **Retried:** `5xx` (`TMSServerError`), `429` (`TMSRateLimitError` honoring numeric `Retry-After`), timeouts (`TMSTimeoutError`), and transport drops (`TMSNetworkError`) with exponential backoff + jitter.
  - **NOT retried:** `400/422` (`TMSValidationError`), `401/403` (`TMSAuthError`), `404` (`TMSNotFoundError`), `409` (`TMSConflictError`).
- **Timeouts:** Separate connect timeout (`5s`) and read/request timeout (`15s`).

---

## 4. Idempotency & Unknown-Outcome Reconciliation

All 5 shipment write endpoints accept `Idempotency-Key`, and live sandbox replay verified `POST /reattempt` with the same key returns the exact same `200` response without double-booking.

`TMSActionService` enforces this 6-step lifecycle with persisted states `pending`, `processing`, `succeeded`, `failed`, `unknown`:

1. Generate deterministic key: `ndr:{logical_ref}:act:{action_type}:v:{payload_sha256_12}`.
2. Persist `shipment_actions` row (`pending`) **before** calling TMS. Reusing the same logical action always returns the existing row & key.
3. Move to `processing`, increment `attempt_count`, commit.
4. Execute HTTP write with `Idempotency-Key` header (blocked locally by `TMSMissingIdempotencyKeyError` if blank):
   - `2xx` → `succeeded` + update `shipments` + append `shipment_timeline`.
   - Non-retryable `4xx` → `failed`.
   - Timeout / network error / exhausted `5xx` or `429` → `unknown`.
5. `reconcile_action(action_id)` fetches `GET /v1/shipments/{awb}`, syncs timeline, and promotes `unknown` → `succeeded` when TMS state confirms the write landed.
6. `retry_action(action_id, raw_payload)` retries strictly with the **exact same stored `idempotency_key`**.

---

## 5. Sandbox Setup Guide (Non-Destructive)

### 5.1 Provision an Isolated Sandbox Tenant
```powershell
Invoke-RestMethod -Method Post `
  -Uri "https://d2fx6o52qv8n2b.cloudfront.net/v1/sandbox/tenants" `
  -ContentType "application/json" `
  -Body '{"name":"dellivery-ndr-rescue-dev"}'
```
Save the returned `api_key` into local `dellivery-ndr-rescue/.env` as `TMS_API_KEY=<key>`. Never commit `.env` or paste the key into frontend code.

### 5.2 Retrieve NDR Records & Inspect Shipment Status
```powershell
$headers = @{ Authorization = "Bearer $env:TMS_API_KEY" }
Invoke-RestMethod -Uri "https://d2fx6o52qv8n2b.cloudfront.net/v1/ndr?status=open&page=1&per_page=50" -Headers $headers
Invoke-RestMethod -Uri "https://d2fx6o52qv8n2b.cloudfront.net/v1/shipments/<AWB>" -Headers $headers
Invoke-RestMethod -Uri "https://d2fx6o52qv8n2b.cloudfront.net/v1/pincodes/560038" -Headers $headers
```

### 5.3 Create a Synthetic Test NDR
```powershell
Invoke-RestMethod -Method Post `
  -Uri "https://d2fx6o52qv8n2b.cloudfront.net/v1/sandbox/ndr" `
  -Headers $headers -ContentType "application/json" `
  -Body '{"reason_code":"CUSTOMER_NOT_REACHABLE","language":"en","customer_name":"Sandbox Test"}'
```

### 5.4 Register a Webhook Receiver
```powershell
Invoke-RestMethod -Method Post `
  -Uri "https://d2fx6o52qv8n2b.cloudfront.net/v1/webhooks" `
  -Headers $headers -ContentType "application/json" `
  -Body '{"url":"https://<your-public-host>/api/webhooks/tms"}'
```

### 5.5 Run Opt-In Live Read-Only Smoke Test
```powershell
$env:RUN_LIVE_TMS_TESTS = "1"
$env:TMS_API_KEY = "<your-sandbox-key>"
pytest tests/test_tms_sandbox_live.py -v
```

---

## 6. Webhook Receiver (`POST /api/webhooks/tms`) & Known Limitations

- Accepts `ndr.created` payloads validated against `WebhookNDRCreatedRequest` (`event: "ndr.created"`, `data: TMSNDREvent`).
- Persists deduplicated receipts in `webhook_events`, upserts `shipments` / `ndr_events` with PII-redacted payloads, and appends `shipment_timeline`.
- Returns `202 Accepted` for new deliveries, `200 OK` (`duplicate: true`) for duplicates, `422` for invalid/unsupported events, `503` if `DATABASE_URL` is unset.

> [!WARNING]
> **Undocumented Webhook Security & Envelope Limitation:** The supplied TMS sandbox docs state `POST /v1/webhooks {"url"}` delivers `ndr.created` events, but **do not document** a signing header, HMAC secret, IP allowlist, or explicit wrapper JSON envelope (we accept `{"event": "ndr.created", "data": <NDREvent>}`). No speculative signature scheme was invented. Treat webhooks solely as low-latency hints and keep paginated `GET /v1/ndr` polling as the source of truth.

---

## 7. Known Rules & Constraints
- **Re-attempt dates:** today to +3 days ahead (IST), **never Sunday** (validated in `validate_reattempt_date`).
- **Scheduled re-attempt ≠ delivered shipment:** `shipment_actions` records the attempt; only TMS status `DELIVERED` sets `shipments.delivered_at`.
