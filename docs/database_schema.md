# Database Schema Design — Dellivery NDR Rescue

**Target RDBMS:** PostgreSQL 15+  
**ORM:** SQLAlchemy 2.0 (declarative models, UTC `TIMESTAMPTZ` everywhere, UUID primary keys)  
**Design Principles:**
1. Strong referential integrity and explicit unique constraints to prevent duplicate courier re-attempts.
2. **Append-only** `shipment_timeline` for complete regulatory and operational auditability.
3. Separation of **scheduled re-attempt** (`shipment_actions`) from **final delivered outcome** (`shipments.status`).
4. Minimal PII storage and strict isolation from AI prompts/logs.

---

## 1. Entity Relationship Diagram

```mermaid
erDiagram
    brand_configurations ||--o{ shipments : "configures"
    shipments ||--o{ ndr_events : "has"
    shipments ||--o{ conversations : "discusses"
    shipments ||--o{ shipment_actions : "executes"
    shipments ||--o{ shipment_timeline : "records"
    shipments ||--o{ reminders : "schedules"
    ndr_events ||--o| conversations : "triggers"
    conversations ||--o{ messages : "contains"
    conversations ||--o{ shipment_actions : "proposes"
    conversations ||--o{ human_takeovers : "escalates"
    conversations ||--o{ reminders : "follows_up"
    users ||--o{ human_takeovers : "claims"
    users ||--o{ shipment_timeline : "acts_on"
    brand_configurations ||--o{ users : "scopes_optional"
```

---

## 2. Table Definitions

### 2.1 `brand_configurations`
Stores per-brand pilot policies (tone, escalation SLA, strict no-promise rules, pilot enablement).

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | Default `gen_random_uuid()` |
| `brand_code` | `VARCHAR(64)` | UNIQUE, NOT NULL | Normalized slug (e.g., `boat`, `bewakoof`) |
| `display_name` | `VARCHAR(128)` | NOT NULL | e.g., `boAt`, `Bewakoof` |
| `pilot_enabled` | `BOOLEAN` | NOT NULL, DEFAULT `true` | Enables automated NDR outreach |
| `default_language` | `VARCHAR(16)` | NOT NULL, DEFAULT `'en'` | Fallback when `preferred_language` is null |
| `max_reminders` | `SMALLINT` | NOT NULL, DEFAULT `1` | Policy cap: 1 reminder only |
| `allow_prepaid_switch` | `BOOLEAN` | NOT NULL, DEFAULT `true` | Allow COD → prepaid link flow |
| `forbidden_promises` | `JSONB` | NOT NULL, DEFAULT `'["discount","refund","free_delivery"]'` | Policy guardrail terms |
| `ops_contact_text` | `VARCHAR(255)` | NULL | Polite escalation contact for `close_politely` |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |

**Indexes:** `ux_brand_configurations_brand_code` (UNIQUE on `brand_code`).

---

### 2.2 `shipments`
Canonical state of a shipment tracked by AWB, explicitly distinguishing rescue attempts from confirmed delivery.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `awb` | `VARCHAR(64)` | UNIQUE, NOT NULL | Air Waybill number |
| `tenant_key_hash` | `CHAR(64)` | NULL | SHA-256 of TMS tenant key (never store raw API key) |
| `brand_id` | `UUID` | FK → `brand_configurations(id)`, NOT NULL | |
| `payment_mode` | `VARCHAR(16)` | NOT NULL | `COD` / `PREPAID` |
| `cod_amount_paise` | `INTEGER` | NOT NULL, CHECK `>= 0` | Store currency in integer paise |
| `customer_name` | `VARCHAR(128)` | NOT NULL | Never logged in plaintext |
| `customer_phone_enc` | `TEXT` | NULL | Encrypted/protected phone (never sent to Gemini) |
| `customer_phone_hash` | `CHAR(64)` | NOT NULL | SHA-256 (+ salt) for opt-out lookup |
| `preferred_language` | `VARCHAR(16)` | NULL | `en`, `hi`, `ta`, `hinglish`, or `NULL` |
| `address_line1_enc` | `TEXT` | NULL | Protected full address (never sent to Gemini) |
| `address_landmark` | `VARCHAR(255)` | NULL | Extracted landmark |
| `address_city` | `VARCHAR(64)` | NOT NULL | |
| `address_pincode` | `CHAR(6)` | NOT NULL | 6-digit pincode |
| `items_summary` | `JSONB` | NOT NULL, DEFAULT `'[]'` | `[{sku, name, qty}]` |
| `status` | `VARCHAR(32)` | NOT NULL | `NDR_OPEN`, `REATTEMPT_SCHEDULED`, `PREPAID_LINK_SENT`, `DELIVERED`, `RTO_CONFIRMED`, `ESCALATED`, `OPTED_OUT` |
| `attempt_count` | `SMALLINT` | NOT NULL, DEFAULT `1` | Latest attempt number |
| `delivered_at` | `TIMESTAMPTZ` | NULL | Set **only** on TMS-confirmed delivery |
| `rto_confirmed_at` | `TIMESTAMPTZ` | NULL | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |

**Indexes:** `ux_shipments_awb` (UNIQUE on `awb`), `ix_shipments_status_updated` (`status`, `updated_at DESC`), `ix_shipments_phone_hash` (`customer_phone_hash`), `ix_shipments_brand_status` (`brand_id`, `status`).

---

### 2.3 `ndr_events`
Immutable snapshot of every NDR event ingested from the TMS feed or webhook.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `shipment_id` | `UUID` | FK → `shipments(id)`, NOT NULL | |
| `ndr_id` | `VARCHAR(64)` | UNIQUE, NOT NULL | External TMS NDR identifier |
| `source` | `VARCHAR(16)` | NOT NULL | `POLL`, `WEBHOOK`, `EVAL` |
| `reason_code` | `VARCHAR(64)` | NOT NULL | e.g., `CUSTOMER_NOT_REACHABLE`, `ADDRESS_ISSUE` |
| `courier_remark` | `VARCHAR(255)` | NULL | Raw courier note |
| `attempt_no` | `SMALLINT` | NOT NULL, CHECK `>= 1` | |
| `attempted_at` | `TIMESTAMPTZ` | NOT NULL | SLA clock start (30-min outreach target) |
| `raw_payload` | `JSONB` | NOT NULL | Redacted/access-controlled source payload |
| `ingested_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |

**Unique Constraints:** `ux_ndr_events_ndr_id` (UNIQUE on `ndr_id`); `ux_ndr_events_shipment_attempt` (UNIQUE on `(shipment_id, attempt_no)`).  
**Indexes:** `ix_ndr_events_attempted_at` (`attempted_at DESC`), `ix_ndr_events_reason_code` (`reason_code`).

---

### 2.4 `conversations`
Tracks a resolution session with a customer for a specific NDR event.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `external_ref` | `VARCHAR(64)` | UNIQUE, NULL | Optional evaluator/channel conversation ID |
| `shipment_id` | `UUID` | FK → `shipments(id)`, NOT NULL | |
| `ndr_event_id` | `UUID` | FK → `ndr_events(id)`, NOT NULL | |
| `channel` | `VARCHAR(32)` | NOT NULL | `EVAL`, `WHATSAPP`, `WEB_SIM` |
| `detected_language` | `VARCHAR(16)` | NULL | `en`, `hi`, `hinglish`, `ta` |
| `state` | `VARCHAR(32)` | NOT NULL | `INIT`, `AWAITING_REPLY`, `AWAITING_CONFIRMATION`, `REMINDER_SENT`, `ACTION_SUBMITTED`, `HANDED_TO_OPS`, `CLOSED_POLITELY`, `OPTED_OUT` |
| `pending_action_payload` | `JSONB` | NULL | Candidate validated action awaiting customer read-back confirmation |
| `resolution_outcome` | `VARCHAR(32)` | NULL | `reattempt`, `address_update`, `prepaid`, `rto`, `no_reply`, `close_politely`, `opt_out` |
| `ai_cost_paise` | `INTEGER` | NOT NULL, DEFAULT `0` | Actual measured LLM cost (for ₹10 target) |
| `channel_cost_paise` | `INTEGER` | NOT NULL, DEFAULT `0` | Actual measured messaging cost |
| `started_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `first_outbound_at` | `TIMESTAMPTZ` | NULL | Used to compute 30-min contact SLA |
| `resolved_at` | `TIMESTAMPTZ` | NULL | Used to compute median resolution time (<2h) |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |

**Unique Constraints:** `ux_conversations_ndr_channel` (`ndr_event_id`, `channel`).  
**Indexes:** `ix_conversations_state_updated` (`state`, `updated_at DESC`), `ix_conversations_shipment_id` (`shipment_id`).

---

### 2.5 `messages`
Ordered log of inbound/outbound turns inside a conversation.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `conversation_id` | `UUID` | FK → `conversations(id)`, NOT NULL | |
| `direction` | `VARCHAR(16)` | NOT NULL | `INBOUND`, `OUTBOUND`, `SYSTEM` |
| `sender_type` | `VARCHAR(16)` | NOT NULL | `CUSTOMER`, `AGENT`, `HUMAN_OPS`, `SYSTEM` |
| `seq_no` | `INTEGER` | NOT NULL | Strictly increasing per conversation |
| `text` | `TEXT` | NOT NULL | Customer/agent message text |
| `redacted_text` | `TEXT` | NULL | Sanitized text sent to Gemini |
| `detected_intent` | `VARCHAR(64)` | NULL | Extracted intent label |
| `model_name` | `VARCHAR(64)` | NULL | Gemini model used (if AI-generated) |
| `prompt_tokens` | `INTEGER` | NULL | Cost telemetry |
| `completion_tokens` | `INTEGER` | NULL | Cost telemetry |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |

**Unique Constraints:** `ux_messages_conv_seq` (`conversation_id`, `seq_no`).  
**Indexes:** `ix_messages_conv_created` (`conversation_id`, `created_at ASC`).

---

### 2.6 `shipment_actions`
Authoritative record of every **validated** action proposed and/or executed against the TMS.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `shipment_id` | `UUID` | FK → `shipments(id)`, NOT NULL | |
| `ndr_event_id` | `UUID` | FK → `ndr_events(id)`, NOT NULL | |
| `conversation_id` | `UUID` | FK → `conversations(id)`, NULL | Nullable if triggered by human ops |
| `action_type` | `VARCHAR(32)` | NOT NULL | `reattempt`, `address_update`, `prepaid`, `rto`, `opt_out` |
| `idempotency_key` | `VARCHAR(128)` | UNIQUE, NOT NULL | Deterministic key sent as `Idempotency-Key` header |
| `validated_payload` | `JSONB` | NOT NULL | Post-validation normalized parameters |
| `customer_confirmed_at` | `TIMESTAMPTZ` | NULL | Mandatory for customer-driven write actions |
| `status` | `VARCHAR(32)` | NOT NULL | `PENDING`, `IN_FLIGHT`, `SUCCEEDED`, `FAILED_RETRYABLE`, `FAILED_TERMINAL`, `CANCELLED` |
| `attempt_count` | `SMALLINT` | NOT NULL, DEFAULT `0` | HTTP retry count |
| `tms_response_code` | `INTEGER` | NULL | Last HTTP status code |
| `tms_response_body` | `JSONB` | NULL | Stored once schema confirmed |
| `last_error` | `TEXT` | NULL | Masked error description |
| `executed_at` | `TIMESTAMPTZ` | NULL | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |

**Unique Constraints:**
- `ux_shipment_actions_idempotency_key` (UNIQUE on `idempotency_key`).
- Partial unique index `ux_shipment_actions_active_per_ndr`: `(ndr_event_id, action_type)` WHERE `status IN ('PENDING', 'IN_FLIGHT', 'SUCCEEDED')` — guarantees **zero double-booked re-attempts** at the database level.

**Indexes:** `ix_shipment_actions_status_updated` (`status`, `updated_at ASC`).

---

### 2.7 `shipment_timeline` *(APPEND-ONLY)*
Immutable chronological audit log of every event across a shipment's lifecycle.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `BIGSERIAL` | PK | Monotonically ordered sequence |
| `shipment_id` | `UUID` | FK → `shipments(id)`, NOT NULL | |
| `actor_type` | `VARCHAR(16)` | NOT NULL | `SYSTEM`, `AI_AGENT`, `RULE_ENGINE`, `CUSTOMER`, `HUMAN_OPS`, `TMS` |
| `actor_user_id` | `UUID` | FK → `users(id)`, NULL | Set when `actor_type = 'HUMAN_OPS'` |
| `event_type` | `VARCHAR(64)` | NOT NULL | e.g., `NDR_INGESTED`, `OUTBOUND_SENT`, `CONFIRMATION_RECEIVED`, `ACTION_VALIDATED`, `ACTION_REJECTED`, `TMS_WRITE_SUCCEEDED`, `TMS_DELIVERED`, `HUMAN_TAKEOVER`, `REMINDER_SENT`, `OPT_OUT_RECORDED` |
| `summary` | `VARCHAR(512)` | NOT NULL | PII-masked human-readable summary |
| `metadata` | `JSONB` | NOT NULL, DEFAULT `'{}'` | Structured, PII-masked event attributes |
| `occurred_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |

**Indexes:** `ix_shipment_timeline_shipment_id_id` (`shipment_id`, `id ASC`), `ix_shipment_timeline_event_type` (`event_type`, `occurred_at DESC`).

**Append-Only Enforcement:**
- Database trigger (`BEFORE UPDATE OR DELETE ON shipment_timeline`) raises an exception rejecting any mutation or deletion.
- Runtime PostgreSQL application role holds `SELECT, INSERT` privileges only (no `UPDATE`, `DELETE`, or `TRUNCATE`).

---

### 2.8 `customer_opt_outs`
Global suppression list ensuring customers who say `STOP` (or equivalent) are never messaged again.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `phone_hash` | `CHAR(64)` | UNIQUE, NOT NULL | Salted SHA-256 of normalized 10-digit phone |
| `source_conversation_id` | `UUID` | FK → `conversations(id)`, NULL | |
| `trigger_phrase` | `VARCHAR(255)` | NULL | e.g., `STOP`, `stop bhejna band karo` |
| `tms_synced` | `BOOLEAN` | NOT NULL, DEFAULT `false` | Whether TMS opt-out endpoint succeeded |
| `tms_synced_at` | `TIMESTAMPTZ` | NULL | |
| `opted_out_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |

**Indexes:** `ux_customer_opt_outs_phone_hash` (UNIQUE on `phone_hash`), `ix_customer_opt_outs_unsynced` (`tms_synced`) WHERE `tms_synced = false`.

---

### 2.9 `human_takeovers`
Tracks ownership when an NDR desk agent takes over a conversation from automation.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `conversation_id` | `UUID` | FK → `conversations(id)`, NOT NULL | |
| `assigned_user_id` | `UUID` | FK → `users(id)`, NOT NULL | |
| `reason` | `VARCHAR(64)` | NOT NULL | `NO_REPLY`, `ABUSIVE`, `MANUAL_CLAIM`, `TMS_ERROR`, `POLICY_BLOCK` |
| `status` | `VARCHAR(24)` | NOT NULL | `ACTIVE`, `RELEASED`, `RESOLVED` |
| `notes` | `TEXT` | NULL | Internal desk note |
| `taken_over_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `released_at` | `TIMESTAMPTZ` | NULL | |

**Unique Constraints:** Partial unique index `ux_human_takeovers_active_conv` (`conversation_id`) WHERE `status = 'ACTIVE'`.  
**Indexes:** `ix_human_takeovers_user_status` (`assigned_user_id`, `status`).

---

### 2.10 `reminders`
Guarantees **at most one** automated follow-up reminder per NDR conversation.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `shipment_id` | `UUID` | FK → `shipments(id)`, NOT NULL | |
| `conversation_id` | `UUID` | FK → `conversations(id)`, NOT NULL | |
| `reminder_no` | `SMALLINT` | NOT NULL, DEFAULT `1`, CHECK `reminder_no = 1` | Hard DB cap: max 1 reminder |
| `scheduled_for` | `TIMESTAMPTZ` | NOT NULL | |
| `sent_at` | `TIMESTAMPTZ` | NULL | |
| `status` | `VARCHAR(24)` | NOT NULL | `SCHEDULED`, `SENT`, `CANCELLED_REPLIED`, `CANCELLED_OPTOUT`, `CANCELLED_TAKEOVER` |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |

**Unique Constraints:** `ux_reminders_conv_no` (`conversation_id`, `reminder_no`).  
**Indexes:** `ix_reminders_due` (`status`, `scheduled_for ASC`) WHERE `status = 'SCHEDULED'`.

---

### 2.11 `users` (Authentication & Desk Access)
Minimal, clean foundation for NDR desk operators, leads, and admins (auth flows deferred past Day 1).

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `email` | `VARCHAR(255)` | UNIQUE, NOT NULL | Stored lowercase |
| `full_name` | `VARCHAR(128)` | NOT NULL | |
| `password_hash` | `TEXT` | NOT NULL | `bcrypt` / `argon2` hash |
| `role` | `VARCHAR(24)` | NOT NULL | `OPS_AGENT`, `OPS_LEAD`, `ADMIN` |
| `brand_id` | `UUID` | FK → `brand_configurations(id)`, NULL | Optional scoping for future brand portal |
| `is_active` | `BOOLEAN` | NOT NULL, DEFAULT `true` | |
| `last_login_at` | `TIMESTAMPTZ` | NULL | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |

**Indexes:** `ux_users_email` (UNIQUE on `email`).

---

## 3. Idempotency Strategy

1. **Ingestion Idempotency:** Every NDR event carries a unique `ndr_id` from the TMS. Duplicate polls or duplicate webhook deliveries hit `ux_ndr_events_ndr_id` and perform a no-op (`ON CONFLICT DO NOTHING`).
2. **Action Write Idempotency:**
   - Before issuing any outbound TMS write, Python creates/locks a `shipment_actions` row with a deterministic key:
     ```
     ndr:{ndr_id}:act:{action_type}:v:{payload_sha256_12}
     ```
   - `ux_shipment_actions_active_per_ndr` prevents two concurrent workers from scheduling competing active actions for the same NDR.
   - The exact same `idempotency_key` is transmitted in the TMS HTTP `Idempotency-Key` header on every retry attempt.
3. **Reminder Idempotency:** `ux_reminders_conv_no` plus `CHECK (reminder_no = 1)` physically prevents spamming more than one reminder per conversation.
4. **Opt-Out Idempotency:** `ux_customer_opt_outs_phone_hash` guarantees duplicate `STOP` messages remain safe and idempotent.
