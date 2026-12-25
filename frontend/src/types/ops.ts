export interface MetricDefinition {
  key: string;
  label: string;
  formula: string;
  note: string;
}

export interface OpsOverviewMetrics {
  contact_rate_pct: number | null;
  resolution_rate_pct: number | null;
  reattempt_scheduling_rate_pct: number | null;
  actual_reattempt_success_rate_pct: number | null;
  confirmed_rto_rate_pct: number | null;
  median_resolution_time_minutes: number | null;
  ai_cost_per_conversation_inr: number | null;
  ai_cost_per_resolved_conversation_inr: number | null;
  cost_per_rescued_shipment_inr: number | null;
  priced_ai_requests: number;
  total_ai_requests: number;
  definitions: MetricDefinition[];
}

export interface OpsOverviewResponse {
  date_from: string | null;
  date_to: string | null;
  total_open_ndrs: number;
  contacted_customers: number;
  awaiting_customer_response: number;
  resolved_conversations: number;
  reattempts_scheduled: number;
  address_updates: number;
  confirmed_rtos: number;
  opt_outs: number;
  human_takeovers_active: number;
  verified_delivered_shipments: number;
  metrics: OpsOverviewMetrics;
  data_notice: string;
}

export interface ShipmentListItem {
  awb: string;
  brand: string;
  customer_masked: string;
  ndr_reason: string | null;
  language: string | null;
  shipment_status: string;
  conversation_id: string | null;
  conversation_status: string | null;
  last_activity: string;
  assigned_operator: string | null;
  human_takeover_active: boolean;
  opted_out: boolean;
  attempt_count: number;
  cod_amount_inr: number;
  recommended_next_action: string;
}

export interface PaginatedShipmentsResponse {
  items: ShipmentListItem[];
  page: number;
  per_page: number;
  total: number;
  total_pages: number;
}

export interface MessageItem {
  id: string;
  seq_no: number;
  direction: string;
  sender_type: string;
  text: string;
  detected_intent: string | null;
  detected_language: string | null;
  confidence: number | null;
  created_at: string;
}

export interface TimelineItem {
  event_id: number;
  awb: string;
  event_type: string;
  timestamp: string;
  actor: string;
  source: string | null;
  summary: string;
  metadata: Record<string, unknown>;
}

export interface ActionItem {
  id: string;
  action_type: string;
  status: string;
  idempotency_key: string;
  attempt_count: number;
  tms_response_code: number | null;
  last_error: string | null;
  executed_at: string | null;
  reconciled_at: string | null;
  created_at: string;
  updated_at: string;
  can_reconcile: boolean;
  can_retry: boolean;
}

export interface TakeoverRecordItem {
  id: string;
  assigned_operator: string;
  reason: string;
  previous_state: string | null;
  status: string;
  notes: string | null;
  taken_over_at: string;
  released_at: string | null;
  released_by: string | null;
  release_notes: string | null;
}

export interface ReminderItem {
  id: string;
  reminder_no: number;
  scheduled_for: string;
  sent_at: string | null;
  status: string;
}

export interface NDREventSummary {
  ndr_id: string;
  source: string;
  status: string;
  reason_code: string;
  courier_remark: string | null;
  attempt_no: number;
  attempted_at: string;
}

export interface ConversationSummary {
  id: string;
  state: string;
  channel: string;
  detected_language: string | null;
  last_intent: string | null;
  last_confidence: number | null;
  resolution_outcome: string | null;
  human_takeover_active: boolean;
  reminder_count: number;
  pending_action_type: string | null;
  extracted_fields: Record<string, unknown>;
  confirmation_status: "not_requested" | "awaiting_confirmation" | "confirmed" | "not_applicable";
  started_at: string;
  first_outbound_at: string | null;
  resolved_at: string | null;
}

export interface ShipmentDetailResponse {
  awb: string;
  brand: string;
  customer_masked: string;
  shipment_status: string;
  payment_mode: string;
  cod_amount_inr: number;
  address_city: string;
  address_pincode: string;
  address_landmark: string | null;
  next_attempt_date: string | null;
  next_attempt_slot: string | null;
  opted_out: boolean;
  delivered_at: string | null;
  rto_confirmed_at: string | null;
  attempt_count: number;
  recommended_next_action: string;
  ndr_events: NDREventSummary[];
  conversation: ConversationSummary | null;
  messages: MessageItem[];
  timeline: TimelineItem[];
  actions: ActionItem[];
  takeover_history: TakeoverRecordItem[];
  reminders: ReminderItem[];
}

export interface ShipmentQueryParams {
  search?: string;
  reason_code?: string;
  shipment_status?: string;
  conversation_status?: string;
  language?: string;
  date_from?: string;
  date_to?: string;
  human_takeover?: boolean;
  opted_out?: boolean;
  sort_by?: "awb" | "last_activity" | "status" | "reason_code";
  sort_dir?: "asc" | "desc";
  page?: number;
  per_page?: number;
}

export type ConsoleRoute = "overview" | "shipments" | "conversations" | "analytics";
