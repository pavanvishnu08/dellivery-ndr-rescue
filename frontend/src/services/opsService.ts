import { apiGet, apiPost } from "./api";
import type {
  ActionItem,
  MessageItem,
  OpsOverviewResponse,
  PaginatedShipmentsResponse,
  ShipmentDetailResponse,
  ShipmentQueryParams,
} from "../types/ops";

export async function fetchOpsOverview(
  fromDate?: string,
  toDate?: string,
  signal?: AbortSignal
): Promise<OpsOverviewResponse> {
  const params = new URLSearchParams();
  if (fromDate) params.set("from_date", fromDate);
  if (toDate) params.set("to_date", toDate);
  const qs = params.toString();
  return apiGet<OpsOverviewResponse>(`/api/ops/overview${qs ? `?${qs}` : ""}`, signal);
}

export async function fetchShipments(
  query: ShipmentQueryParams,
  signal?: AbortSignal
): Promise<PaginatedShipmentsResponse> {
  const params = new URLSearchParams();
  if (query.search) params.set("search", query.search);
  if (query.reason_code) params.set("reason_code", query.reason_code);
  if (query.shipment_status) params.set("shipment_status", query.shipment_status);
  if (query.conversation_status) params.set("conversation_status", query.conversation_status);
  if (query.language) params.set("language", query.language);
  if (query.date_from) params.set("date_from", query.date_from);
  if (query.date_to) params.set("date_to", query.date_to);
  if (query.human_takeover !== undefined) params.set("human_takeover", String(query.human_takeover));
  if (query.opted_out !== undefined) params.set("opted_out", String(query.opted_out));
  if (query.sort_by) params.set("sort_by", query.sort_by);
  if (query.sort_dir) params.set("sort_dir", query.sort_dir);
  params.set("page", String(query.page ?? 1));
  params.set("per_page", String(query.per_page ?? 20));
  return apiGet<PaginatedShipmentsResponse>(`/api/ops/shipments?${params.toString()}`, signal);
}

export async function fetchShipmentDetail(
  awb: string,
  signal?: AbortSignal
): Promise<ShipmentDetailResponse> {
  return apiGet<ShipmentDetailResponse>(`/api/ops/shipments/${encodeURIComponent(awb)}`, signal);
}

export async function startTakeover(
  conversationId: string,
  payload: { assigned_operator: string; reason: string; notes?: string }
): Promise<void> {
  await apiPost(`/api/ops/conversations/${encodeURIComponent(conversationId)}/takeover`, payload);
}

export async function resumeAutomation(
  conversationId: string,
  payload: { released_by: string; notes?: string }
): Promise<void> {
  await apiPost(`/api/ops/conversations/${encodeURIComponent(conversationId)}/resume`, payload);
}

export async function sendOperatorMessage(
  conversationId: string,
  payload: { operator: string; text: string }
): Promise<{ message: MessageItem; conversation_state: string }> {
  return apiPost<{ message: MessageItem; conversation_state: string }>(
    `/api/ops/conversations/${encodeURIComponent(conversationId)}/messages`,
    payload
  );
}

export async function reconcileAction(
  actionId: string
): Promise<{ action: ActionItem; message: string }> {
  return apiPost<{ action: ActionItem; message: string }>(
    `/api/ops/actions/${encodeURIComponent(actionId)}/reconcile`,
    {}
  );
}

export async function retryAction(
  actionId: string,
  payload: Record<string, unknown> = {}
): Promise<{ action: ActionItem; message: string }> {
  return apiPost<{ action: ActionItem; message: string }>(
    `/api/ops/actions/${encodeURIComponent(actionId)}/retry`,
    { payload }
  );
}
