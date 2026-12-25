import React, { useState } from "react";
import { PauseCircle, PlayCircle, Send, ShieldAlert } from "lucide-react";
import { StatusBadge } from "./StatusBadge";
import {
  resumeAutomation,
  sendOperatorMessage,
  startTakeover,
} from "../services/opsService";
import type { ShipmentDetailResponse } from "../types/ops";

interface ConversationPanelProps {
  detail: ShipmentDetailResponse;
  onRefresh: () => Promise<void> | void;
}

const CONFIRM_LABEL: Record<string, { label: string; tone: "success" | "warning" | "neutral" }> = {
  confirmed: { label: "Confirmed", tone: "success" },
  awaiting_confirmation: { label: "Awaiting Confirmation", tone: "warning" },
  not_requested: { label: "Not Requested", tone: "neutral" },
  not_applicable: { label: "Not Applicable", tone: "neutral" },
};

export const ConversationPanel: React.FC<ConversationPanelProps> = ({ detail, onRefresh }) => {
  const conv = detail.conversation;
  const [operatorName, setOperatorName] = useState("ops-lead");
  const [takeoverReason, setTakeoverReason] = useState("Manual operator review");
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  if (!conv) {
    return (
      <div className="rounded border border-slate-200 bg-white px-5 py-10 text-center text-sm text-slate-500">
        No conversation has been initiated for AWB <span className="font-mono font-medium">{detail.awb}</span>.
      </div>
    );
  }

  const isTakeover = conv.human_takeover_active || conv.state === "human_takeover";
  const isOptedOut = detail.opted_out || conv.state === "opted_out";
  const confirmMeta = CONFIRM_LABEL[conv.confirmation_status] ?? CONFIRM_LABEL.not_requested;

  const handleTakeover = async () => {
    setBusy(true);
    setActionError(null);
    try {
      await startTakeover(conv.id, {
        assigned_operator: operatorName.trim() || "ops-lead",
        reason: takeoverReason.trim() || "Manual takeover",
      });
      await onRefresh();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to start takeover.");
    } finally {
      setBusy(false);
    }
  };

  const handleResume = async () => {
    setBusy(true);
    setActionError(null);
    try {
      await resumeAutomation(conv.id, {
        released_by: operatorName.trim() || "ops-lead",
      });
      await onRefresh();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to resume automation.");
    } finally {
      setBusy(false);
    }
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draft.trim()) return;
    setBusy(true);
    setActionError(null);
    try {
      await sendOperatorMessage(conv.id, {
        operator: operatorName.trim() || "ops-lead",
        text: draft.trim(),
      });
      setDraft("");
      await onRefresh();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to send message.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
      {/* Chat thread */}
      <div className="flex flex-col rounded border border-slate-200 bg-white lg:col-span-2">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold text-navy-900">Conversation</span>
            <StatusBadge
              label={conv.state.replace(/_/g, " ")}
              tone={
                isOptedOut
                  ? "error"
                  : isTakeover
                    ? "warning"
                    : conv.state === "resolved"
                      ? "success"
                      : "neutral"
              }
            />
            {conv.detected_language && (
              <span className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[11px] font-medium uppercase text-slate-600">
                {conv.detected_language}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {!isOptedOut && !isTakeover && (
              <button
                type="button"
                onClick={handleTakeover}
                disabled={busy}
                className="inline-flex items-center gap-1.5 rounded border border-amber-300 bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-900 hover:bg-amber-100 disabled:opacity-50"
              >
                <PauseCircle className="h-3.5 w-3.5" />
                Take Over
              </button>
            )}
            {!isOptedOut && isTakeover && (
              <button
                type="button"
                onClick={handleResume}
                disabled={busy}
                className="inline-flex items-center gap-1.5 rounded border border-brand-600 bg-brand-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-brand-700 disabled:opacity-50"
              >
                <PlayCircle className="h-3.5 w-3.5" />
                Resume Automation
              </button>
            )}
          </div>
        </div>

        {isOptedOut && (
          <div className="flex items-center gap-2 border-b border-red-200 bg-red-50 px-4 py-2 text-xs text-red-800">
            <ShieldAlert className="h-4 w-4 shrink-0" />
            Customer has opted out. Automated and manual outreach are permanently blocked.
          </div>
        )}

        {isTakeover && !isOptedOut && (
          <div className="border-b border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-900">
            Human takeover is active — automatic AI replies and reminders are paused.
          </div>
        )}

        {actionError && (
          <div className="border-b border-red-200 bg-red-50 px-4 py-2 text-xs text-red-700">
            {actionError}
          </div>
        )}

        <div className="max-h-[420px] min-h-[240px] flex-1 space-y-2.5 overflow-y-auto bg-slate-50 px-4 py-4">
          {detail.messages.length === 0 && (
            <p className="py-8 text-center text-xs text-slate-500">No messages recorded yet.</p>
          )}
          {detail.messages.map((m) => {
            const isInbound = m.direction === "INBOUND";
            const isHumanOps = m.sender_type === "HUMAN_OPS";
            return (
              <div
                key={m.id}
                className={`flex ${isInbound ? "justify-start" : "justify-end"}`}
              >
                <div
                  className={`max-w-[82%] rounded border px-3 py-2 text-sm ${
                    isInbound
                      ? "border-slate-200 bg-white text-slate-900"
                      : isHumanOps
                        ? "border-amber-200 bg-amber-50 text-slate-900"
                        : "border-brand-100 bg-brand-50 text-navy-900"
                  }`}
                >
                  <div className="mb-1 flex items-center justify-between gap-3 text-[11px] text-slate-500">
                    <span className="font-semibold uppercase tracking-wide">
                      {isInbound ? "Customer" : isHumanOps ? "Human Operator" : "AI Agent"}
                    </span>
                    <span className="font-mono">
                      {new Date(m.created_at).toLocaleTimeString([], {
                        hour: "2-digit",
                        minute: "2-digit",
                      })}
                    </span>
                  </div>
                  <p className="whitespace-pre-wrap leading-snug">{m.text}</p>
                  {m.detected_intent && (
                    <p className="mt-1 text-[11px] text-slate-500">
                      Intent: <span className="font-medium">{m.detected_intent}</span>
                      {m.confidence !== null ? ` (${Math.round(m.confidence * 100)}%)` : ""}
                    </p>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        {/* Composer (enabled only during active human takeover and not opted out) */}
        <form onSubmit={handleSend} className="border-t border-slate-200 bg-white px-4 py-3">
          {!isTakeover && !isOptedOut && (
            <div className="mb-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
              <input
                type="text"
                value={operatorName}
                onChange={(e) => setOperatorName(e.target.value)}
                placeholder="Operator ID"
                className="rounded border border-slate-200 px-2.5 py-1.5 text-xs focus:border-brand-600 focus:outline-none"
                aria-label="Operator ID"
              />
              <input
                type="text"
                value={takeoverReason}
                onChange={(e) => setTakeoverReason(e.target.value)}
                placeholder="Takeover reason"
                className="rounded border border-slate-200 px-2.5 py-1.5 text-xs focus:border-brand-600 focus:outline-none"
                aria-label="Takeover reason"
              />
            </div>
          )}
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              disabled={!isTakeover || isOptedOut || busy}
              placeholder={
                isOptedOut
                  ? "Messaging disabled (customer opted out)"
                  : isTakeover
                    ? "Type operator message…"
                    : "Click Take Over above to send a manual message"
              }
              className="flex-1 rounded border border-slate-200 px-3 py-1.5 text-sm disabled:bg-slate-50 disabled:text-slate-400 focus:border-brand-600 focus:outline-none"
            />
            <button
              type="submit"
              disabled={!isTakeover || isOptedOut || busy || !draft.trim()}
              className="inline-flex items-center gap-1.5 rounded bg-brand-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-brand-700 disabled:opacity-40"
            >
              <Send className="h-3.5 w-3.5" />
              Send
            </button>
          </div>
        </form>
      </div>

      {/* Extracted context sidebar */}
      <div className="space-y-4">
        <div className="rounded border border-slate-200 bg-white p-4">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Extracted Details
          </h4>
          <dl className="mt-3 space-y-2 text-xs">
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">Confirmation</dt>
              <dd>
                <StatusBadge label={confirmMeta.label} tone={confirmMeta.tone} />
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">Last Intent</dt>
              <dd className="font-medium text-navy-900">{conv.last_intent || "—"}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">Confidence</dt>
              <dd className="font-mono text-navy-900">
                {conv.last_confidence !== null ? `${Math.round(conv.last_confidence * 100)}%` : "—"}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">Language</dt>
              <dd className="uppercase text-navy-900">{conv.detected_language || "Unknown"}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">Reminders Sent</dt>
              <dd className="font-mono text-navy-900">{conv.reminder_count} / 1</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">Outcome</dt>
              <dd className="font-medium text-navy-900">{conv.resolution_outcome || "—"}</dd>
            </div>
          </dl>

          {Object.keys(conv.extracted_fields).length > 0 && (
            <div className="mt-3 border-t border-slate-100 pt-3">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Pending Action Payload
              </p>
              <pre className="mt-1.5 overflow-x-auto rounded bg-slate-50 p-2 font-mono text-[11px] text-slate-700">
                {JSON.stringify(conv.extracted_fields, null, 2)}
              </pre>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
