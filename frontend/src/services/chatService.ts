import { apiGet, apiPost } from "./api";

export interface ChatMessageDTO {
  id: string;
  direction: "INBOUND" | "OUTBOUND" | string;
  sender_type: "CUSTOMER" | "AGENT" | "HUMAN_OPS" | string;
  text: string;
  created_at: string;
}

export interface ChatSessionResponse {
  conversation_id: string;
  awb: string;
  state: string;
  detected_language: string | null;
  opted_out: boolean;
  human_takeover_active: boolean;
  resolution_outcome: string | null;
  messages: ChatMessageDTO[];
}

export async function startCustomerChat(awb: string): Promise<ChatSessionResponse> {
  return apiPost<ChatSessionResponse>("/api/chat/sessions", { awb });
}

export async function fetchCustomerChat(
  conversationId: string,
  signal?: AbortSignal
): Promise<ChatSessionResponse> {
  return apiGet<ChatSessionResponse>(
    `/api/chat/sessions/${encodeURIComponent(conversationId)}`,
    signal
  );
}

export async function sendCustomerChatMessage(
  conversationId: string,
  text: string
): Promise<ChatSessionResponse> {
  return apiPost<ChatSessionResponse>(
    `/api/chat/sessions/${encodeURIComponent(conversationId)}/messages`,
    { text }
  );
}
