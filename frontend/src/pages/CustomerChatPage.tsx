import React, { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, PackageCheck, Send, ShieldAlert } from "lucide-react";
import {
  fetchCustomerChat,
  sendCustomerChatMessage,
  startCustomerChat,
  type ChatSessionResponse,
} from "../services/chatService";

export const CustomerChatPage: React.FC = () => {
  const initialAwb =
    new URLSearchParams(window.location.search).get("awb")?.trim() || "";
  const [awbInput, setAwbInput] = useState(initialAwb);
  const [session, setSession] = useState<ChatSessionResponse | null>(null);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  const openSession = useCallback(async (awb: string) => {
    const cleaned = awb.trim();
    if (!cleaned) return;
    setLoading(true);
    setError(null);
    try {
      const data = await startCustomerChat(cleaned);
      setSession(data);
      const nextUrl = `/chat?awb=${encodeURIComponent(data.awb)}`;
      if (window.location.pathname + window.location.search !== nextUrl) {
        window.history.replaceState({}, "", nextUrl);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to start delivery chat.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (initialAwb) {
      void openSession(initialAwb);
    }
  }, [initialAwb, openSession]);

  // Poll every 5s so human operator replies & automated reminders appear live
  useEffect(() => {
    if (!session || session.opted_out) return;
    const convId = session.conversation_id;
    const interval = window.setInterval(() => {
      const controller = new AbortController();
      fetchCustomerChat(convId, controller.signal)
        .then((fresh) => setSession(fresh))
        .catch(() => {
          // keep current view on transient poll error
        });
    }, 5000);
    return () => window.clearInterval(interval);
  }, [session?.conversation_id, session?.opted_out]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [session?.messages.length]);

  const handleStartSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await openSession(awbInput);
  };

  const handleSendMessage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!session || !draft.trim() || session.opted_out) return;
    const text = draft.trim();
    setDraft("");
    setSending(true);
    setError(null);
    try {
      const updated = await sendCustomerChatMessage(session.conversation_id, text);
      setSession(updated);
    } catch (err) {
      setDraft(text);
      setError(err instanceof Error ? err.message : "Message could not be sent.");
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-100 px-3 py-4 sm:py-8">
      <div className="flex h-[calc(100vh-2rem)] max-h-[760px] w-full max-w-md flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        {/* WhatsApp-style support header */}
        <header className="flex items-center justify-between bg-navy-900 px-4 py-3 text-white">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-full bg-brand-600 text-xs font-semibold">
              <PackageCheck className="h-4 w-4" />
            </div>
            <div className="leading-tight">
              <p className="text-sm font-semibold">Dellivery Support</p>
              <p className="text-[11px] text-slate-300">
                {session
                  ? `Order ${session.awb}${session.detected_language ? ` · ${session.detected_language.toUpperCase()}` : ""}`
                  : "Delivery Resolution Assistant"}
              </p>
            </div>
          </div>
          {session && (
            <button
              type="button"
              onClick={() => {
                setSession(null);
                setAwbInput("");
                window.history.replaceState({}, "", "/chat");
              }}
              className="rounded border border-white/20 px-2 py-1 text-[11px] text-slate-200 hover:bg-white/10"
            >
              Change AWB
            </button>
          )}
        </header>

        {/* Body */}
        {!session ? (
          <div className="flex flex-1 flex-col justify-center bg-slate-50 px-6 py-8">
            <h1 className="text-base font-semibold text-navy-900">
              Reschedule or fix your delivery
            </h1>
            <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
              Enter your shipment AWB to view the delivery update and reply in any
              language (English, Hinglish, Hindi, Tamil, Telugu, Kannada, Bengali, and more).
            </p>
            <form onSubmit={handleStartSubmit} className="mt-5 space-y-3">
              <input
                type="text"
                value={awbInput}
                onChange={(e) => setAwbInput(e.target.value)}
                placeholder="Enter AWB (e.g. DLV_DEMO_1001)"
                required
                className="w-full rounded border border-slate-300 bg-white px-3 py-2 font-mono text-sm focus:border-brand-600 focus:outline-none"
                aria-label="Shipment AWB"
              />
              {error && (
                <div className="flex items-start gap-2 rounded border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                  <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span>{error}</span>
                </div>
              )}
              <button
                type="submit"
                disabled={loading || !awbInput.trim()}
                className="w-full rounded bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50"
              >
                {loading ? "Opening chat…" : "Start Delivery Chat"}
              </button>
            </form>
            <p className="mt-6 text-center text-[11px] text-slate-400">
              Reply <strong className="text-slate-600">STOP</strong> anytime to opt out of messages.
            </p>
          </div>
        ) : (
          <>
            {session.opted_out && (
              <div className="flex items-center gap-2 border-b border-red-200 bg-red-50 px-4 py-2 text-xs text-red-800">
                <ShieldAlert className="h-4 w-4 shrink-0" />
                You have opted out. No further messages will be sent.
              </div>
            )}
            {session.human_takeover_active && !session.opted_out && (
              <div className="border-b border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-900">
                A delivery specialist has joined this chat.
              </div>
            )}
            {error && (
              <div className="border-b border-red-200 bg-red-50 px-4 py-2 text-xs text-red-700">
                {error}
              </div>
            )}

            <div className="flex-1 space-y-2.5 overflow-y-auto bg-slate-100 px-3.5 py-4">
              {session.messages.map((m) => {
                const isCustomer = m.direction === "INBOUND";
                const isHumanOps = m.sender_type === "HUMAN_OPS";
                return (
                  <div
                    key={m.id}
                    className={`flex ${isCustomer ? "justify-end" : "justify-start"}`}
                  >
                    <div
                      className={`max-w-[85%] rounded-lg px-3 py-2 text-sm shadow-sm ${
                        isCustomer
                          ? "bg-brand-600 text-white"
                          : isHumanOps
                            ? "border border-amber-200 bg-amber-50 text-slate-900"
                            : "border border-slate-200 bg-white text-slate-900"
                      }`}
                    >
                      {!isCustomer && (
                        <p className="mb-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                          {isHumanOps ? "Support Specialist" : "Dellivery Assistant"}
                        </p>
                      )}
                      <p className="whitespace-pre-wrap leading-snug">{m.text}</p>
                      <p
                        className={`mt-1 text-right font-mono text-[10px] ${
                          isCustomer ? "text-blue-100" : "text-slate-400"
                        }`}
                      >
                        {new Date(m.created_at).toLocaleTimeString([], {
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                      </p>
                    </div>
                  </div>
                );
              })}
              <div ref={endRef} />
            </div>

            <form
              onSubmit={handleSendMessage}
              className="flex items-center gap-2 border-t border-slate-200 bg-white px-3 py-2.5"
            >
              <input
                type="text"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                disabled={session.opted_out || sending}
                placeholder={
                  session.opted_out
                    ? "Chat closed (opted out)"
                    : "Type a message in any language…"
                }
                className="flex-1 rounded-full border border-slate-300 bg-slate-50 px-4 py-2 text-sm focus:border-brand-600 focus:bg-white focus:outline-none disabled:opacity-60"
              />
              <button
                type="submit"
                disabled={session.opted_out || sending || !draft.trim()}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-brand-600 text-white hover:bg-brand-700 disabled:opacity-40"
                aria-label="Send message"
              >
                <Send className="h-4 w-4" />
              </button>
            </form>
          </>
        )}
      </div>
      <a
        href="/"
        className="mt-3 text-[11px] text-slate-400 hover:text-slate-600 hover:underline"
      >
        Operations Console →
      </a>
    </div>
  );
};
