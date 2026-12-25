import React, { useCallback, useEffect, useState } from "react";
import { AlertCircle, ArrowLeft, RefreshCw } from "lucide-react";
import { ConversationPanel } from "../components/ConversationPanel";
import { StatusBadge } from "../components/StatusBadge";
import {
  fetchShipmentDetail,
  reconcileAction,
  retryAction,
} from "../services/opsService";
import type { ShipmentDetailResponse } from "../types/ops";

interface ShipmentDetailPageProps {
  awb: string;
  onBack: () => void;
}

type DetailTab = "overview" | "conversation" | "timeline" | "actions";

export const ShipmentDetailPage: React.FC<ShipmentDetailPageProps> = ({ awb, onBack }) => {
  const [detail, setDetail] = useState<ShipmentDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [busyActionId, setBusyActionId] = useState<string | null>(null);
  const [tab, setTab] = useState<DetailTab>("overview");

  const load = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const resp = await fetchShipmentDetail(awb, signal);
        setDetail(resp);
      } catch (err) {
        if (signal?.aborted) return;
        setDetail(null);
        setError(err instanceof Error ? err.message : "Failed to load shipment detail.");
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [awb]
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const handleReconcile = async (actionId: string) => {
    setBusyActionId(actionId);
    setActionMsg(null);
    setError(null);
    try {
      const resp = await reconcileAction(actionId);
      setActionMsg(resp.message);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reconcile action.");
    } finally {
      setBusyActionId(null);
    }
  };

  const handleRetry = async (actionId: string) => {
    setBusyActionId(actionId);
    setActionMsg(null);
    setError(null);
    try {
      const resp = await retryAction(actionId);
      setActionMsg(resp.message);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to retry action.");
    } finally {
      setBusyActionId(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onBack}
            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-navy-700 hover:bg-slate-50"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back
          </button>
          <div>
            <h2 className="font-mono text-base font-semibold text-navy-900">{awb}</h2>
            {detail && (
              <p className="text-xs text-slate-500">
                {detail.brand} &middot; {detail.customer_masked} &middot; Attempt #{detail.attempt_count}
              </p>
            )}
          </div>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-navy-700 hover:bg-slate-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {actionMsg && (
        <div className="rounded border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-800">
          {actionMsg}
        </div>
      )}

      {loading && !detail && !error && (
        <div className="rounded border border-slate-200 bg-white px-5 py-8 text-center text-sm text-slate-500">
          Loading shipment details…
        </div>
      )}

      {detail && (
        <>
          {/* Tabs */}
          <div className="flex gap-1 border-b border-slate-200">
            {(
              [
                { id: "overview", label: "Overview" },
                { id: "conversation", label: `Conversation (${detail.messages.length})` },
                { id: "timeline", label: `Timeline (${detail.timeline.length})` },
                { id: "actions", label: `Actions (${detail.actions.length})` },
              ] as const
            ).map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`border-b-2 px-3.5 py-2 text-xs font-medium transition-colors ${
                  tab === item.id
                    ? "border-brand-600 text-brand-700"
                    : "border-transparent text-slate-500 hover:text-navy-900"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>

          {tab === "overview" && (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div className="rounded border border-slate-200 bg-white p-4">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Shipment Information
                </h3>
                <dl className="mt-3 space-y-2 text-xs">
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Status</dt>
                    <dd>
                      <StatusBadge
                        label={detail.shipment_status}
                        tone={
                          detail.delivered_at
                            ? "success"
                            : detail.opted_out
                              ? "error"
                              : "neutral"
                        }
                      />
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Payment Mode / COD</dt>
                    <dd className="font-mono text-navy-900">
                      {detail.payment_mode} &middot; ₹{detail.cod_amount_inr.toFixed(0)}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">City / Pincode</dt>
                    <dd className="text-navy-900">
                      {detail.address_city} ({detail.address_pincode})
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Landmark</dt>
                    <dd className="text-navy-900">{detail.address_landmark || "—"}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Scheduled Re-attempt</dt>
                    <dd className="font-mono text-navy-900">
                      {detail.next_attempt_date
                        ? `${detail.next_attempt_date} (${detail.next_attempt_slot || ""})`
                        : "—"}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Verified Delivered At</dt>
                    <dd className="font-mono text-emerald-700">
                      {detail.delivered_at ? new Date(detail.delivered_at).toLocaleString() : "Not delivered"}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Recommended Next Action</dt>
                    <dd className="font-medium text-brand-700">{detail.recommended_next_action}</dd>
                  </div>
                </dl>
              </div>

              <div className="rounded border border-slate-200 bg-white p-4">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  NDR Events ({detail.ndr_events.length})
                </h3>
                <div className="mt-3 space-y-2">
                  {detail.ndr_events.length === 0 && (
                    <p className="text-xs text-slate-500">No NDR snapshots recorded.</p>
                  )}
                  {detail.ndr_events.map((ev) => (
                    <div
                      key={ev.ndr_id}
                      className="rounded border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-semibold text-navy-900">{ev.ndr_id}</span>
                        <StatusBadge label={ev.status} tone="neutral" />
                      </div>
                      <p className="mt-1 font-medium text-navy-800">{ev.reason_code}</p>
                      {ev.courier_remark && (
                        <p className="text-slate-600">{ev.courier_remark}</p>
                      )}
                      <p className="mt-1 font-mono text-[11px] text-slate-500">
                        Attempt #{ev.attempt_no} &middot; {ev.source} &middot;{" "}
                        {new Date(ev.attempted_at).toLocaleString()}
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {tab === "conversation" && (
            <ConversationPanel detail={detail} onRefresh={() => load()} />
          )}

          {tab === "timeline" && (
            <div className="rounded border border-slate-200 bg-white">
              <div className="border-b border-slate-200 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
                Append-Only Shipment Timeline
              </div>
              <div className="divide-y divide-slate-200">
                {detail.timeline.length === 0 && (
                  <p className="px-4 py-8 text-center text-xs text-slate-500">
                    No timeline events recorded yet.
                  </p>
                )}
                {detail.timeline.map((ev) => (
                  <div key={ev.event_id} className="px-4 py-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[11px] text-slate-400">#{ev.event_id}</span>
                        <span className="font-semibold text-navy-900">{ev.event_type}</span>
                        <StatusBadge label={ev.actor} tone="neutral" />
                        {ev.source && (
                          <span className="text-[11px] text-slate-500">{ev.source}</span>
                        )}
                      </div>
                      <span className="font-mono text-[11px] text-slate-500">
                        {new Date(ev.timestamp).toLocaleString()}
                      </span>
                    </div>
                    <p className="mt-1 text-slate-700">{ev.summary}</p>
                    {Object.keys(ev.metadata).length > 0 && (
                      <pre className="mt-1.5 overflow-x-auto rounded bg-slate-50 p-2 font-mono text-[11px] text-slate-600">
                        {JSON.stringify(ev.metadata, null, 2)}
                      </pre>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {tab === "actions" && (
            <div className="overflow-hidden rounded border border-slate-200 bg-white">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 font-semibold uppercase tracking-wide text-slate-500">
                      <th className="px-4 py-2.5">Type</th>
                      <th className="px-4 py-2.5">Status</th>
                      <th className="px-4 py-2.5">Idempotency Key</th>
                      <th className="px-4 py-2.5">Attempts / HTTP</th>
                      <th className="px-4 py-2.5">Error</th>
                      <th className="px-4 py-2.5">Controls</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {detail.actions.length === 0 && (
                      <tr>
                        <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                          No TMS actions recorded for this shipment.
                        </td>
                      </tr>
                    )}
                    {detail.actions.map((a) => (
                      <tr key={a.id}>
                        <td className="px-4 py-2.5 font-medium text-navy-900">{a.action_type}</td>
                        <td className="px-4 py-2.5">
                          <StatusBadge
                            label={a.status}
                            tone={
                              a.status === "succeeded"
                                ? "success"
                                : a.status === "failed"
                                  ? "error"
                                  : a.status === "unknown"
                                    ? "warning"
                                    : "neutral"
                            }
                          />
                        </td>
                        <td className="px-4 py-2.5 font-mono text-[11px] text-slate-600">
                          {a.idempotency_key}
                        </td>
                        <td className="px-4 py-2.5 font-mono text-slate-700">
                          {a.attempt_count} / {a.tms_response_code ?? "—"}
                        </td>
                        <td className="px-4 py-2.5 text-red-700">{a.last_error || "—"}</td>
                        <td className="px-4 py-2.5">
                          <div className="flex gap-1.5">
                            {a.can_reconcile && (
                              <button
                                type="button"
                                disabled={busyActionId === a.id}
                                onClick={() => void handleReconcile(a.id)}
                                className="rounded border border-brand-600 bg-brand-50 px-2 py-1 text-[11px] font-medium text-brand-700 hover:bg-brand-100 disabled:opacity-50"
                              >
                                Reconcile
                              </button>
                            )}
                            {a.can_retry && (
                              <button
                                type="button"
                                disabled={busyActionId === a.id}
                                onClick={() => void handleRetry(a.id)}
                                className="rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium text-navy-800 hover:bg-slate-50 disabled:opacity-50"
                              >
                                Retry (Same Key)
                              </button>
                            )}
                            {!a.can_reconcile && !a.can_retry && (
                              <span className="text-slate-400">—</span>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
};
