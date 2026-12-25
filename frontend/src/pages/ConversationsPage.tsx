import React, { useCallback, useEffect, useState } from "react";
import { AlertCircle } from "lucide-react";
import { ConversationPanel } from "../components/ConversationPanel";
import { StatusBadge } from "../components/StatusBadge";
import { fetchShipmentDetail, fetchShipments } from "../services/opsService";
import type { ShipmentDetailResponse, ShipmentListItem } from "../types/ops";

export const ConversationsPage: React.FC = () => {
  const [items, setItems] = useState<ShipmentListItem[]>([]);
  const [selectedAwb, setSelectedAwb] = useState<string | null>(null);
  const [detail, setDetail] = useState<ShipmentDetailResponse | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadList = useCallback(async (signal?: AbortSignal) => {
    setLoadingList(true);
    setError(null);
    try {
      const resp = await fetchShipments({ page: 1, per_page: 50 }, signal);
      const withConv = resp.items.filter((i) => i.conversation_id !== null);
      setItems(withConv);
      if (withConv.length > 0) {
        setSelectedAwb((prev) => prev ?? withConv[0].awb);
      }
    } catch (err) {
      if (signal?.aborted) return;
      setError(err instanceof Error ? err.message : "Failed to load conversations.");
    } finally {
      if (!signal?.aborted) setLoadingList(false);
    }
  }, []);

  const loadDetail = useCallback(async (awb: string, signal?: AbortSignal) => {
    try {
      const resp = await fetchShipmentDetail(awb, signal);
      setDetail(resp);
    } catch (err) {
      if (signal?.aborted) return;
      setError(err instanceof Error ? err.message : "Failed to load conversation.");
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadList(controller.signal);
    return () => controller.abort();
  }, [loadList]);

  useEffect(() => {
    if (!selectedAwb) {
      setDetail(null);
      return;
    }
    const controller = new AbortController();
    void loadDetail(selectedAwb, controller.signal);
    return () => controller.abort();
  }, [selectedAwb, loadDetail]);

  return (
    <div className="space-y-4">
      <div className="border-b border-slate-200 pb-3">
        <h2 className="text-lg font-semibold text-navy-900">Conversation Workspace</h2>
        <p className="mt-0.5 text-xs text-slate-600">
          Inspect live AI and human operator chats, extracted details, and takeover controls.
        </p>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-4">
        <div className="rounded border border-slate-200 bg-white xl:col-span-1">
          <div className="border-b border-slate-200 px-3.5 py-2.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
            Conversations ({items.length})
          </div>
          <div className="max-h-[540px] divide-y divide-slate-200 overflow-y-auto">
            {loadingList && (
              <p className="px-3.5 py-6 text-center text-xs text-slate-500">Loading…</p>
            )}
            {!loadingList && items.length === 0 && (
              <p className="px-3.5 py-6 text-center text-xs text-slate-500">
                No conversations recorded yet.
              </p>
            )}
            {items.map((item) => {
              const active = item.awb === selectedAwb;
              return (
                <button
                  key={item.awb}
                  type="button"
                  onClick={() => setSelectedAwb(item.awb)}
                  className={`w-full px-3.5 py-3 text-left transition-colors ${
                    active ? "bg-brand-50" : "hover:bg-slate-50"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-navy-900">
                      {item.awb}
                    </span>
                    <StatusBadge
                      label={(item.conversation_status || "unknown").replace(/_/g, " ")}
                      tone={
                        item.opted_out
                          ? "error"
                          : item.human_takeover_active
                            ? "warning"
                            : item.conversation_status === "resolved"
                              ? "success"
                              : "neutral"
                      }
                    />
                  </div>
                  <p className="mt-1 text-[11px] text-slate-600">{item.ndr_reason || "—"}</p>
                  <p className="mt-0.5 text-[11px] text-slate-400 uppercase">
                    {item.language || "unknown"} &middot; {item.brand}
                  </p>
                </button>
              );
            })}
          </div>
        </div>

        <div className="xl:col-span-3">
          {detail ? (
            <ConversationPanel
              detail={detail}
              onRefresh={async () => {
                if (selectedAwb) {
                  await Promise.all([loadList(), loadDetail(selectedAwb)]);
                }
              }}
            />
          ) : (
            <div className="rounded border border-slate-200 bg-white px-5 py-12 text-center text-xs text-slate-500">
              Select a conversation to inspect its transcript and controls.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
