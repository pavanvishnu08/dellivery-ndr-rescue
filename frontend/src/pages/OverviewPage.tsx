import React, { useCallback, useEffect, useState } from "react";
import { AlertCircle, ArrowRight, RefreshCw } from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { fetchOpsOverview } from "../services/opsService";
import type { ConsoleRoute, OpsOverviewResponse } from "../types/ops";

interface OverviewPageProps {
  onNavigate: (route: ConsoleRoute) => void;
}

function fmtPct(val: number | null): string {
  return val === null ? "—" : `${val.toFixed(1)}%`;
}

function fmtInr(val: number | null): string {
  return val === null ? "Unmeasured" : `₹${val.toFixed(2)}`;
}

export const OverviewPage: React.FC<OverviewPageProps> = ({ onNavigate }) => {
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [data, setData] = useState<OpsOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const resp = await fetchOpsOverview(fromDate || undefined, toDate || undefined, signal);
      setData(resp);
    } catch (err) {
      if (signal?.aborted) return;
      setData(null);
      setError(err instanceof Error ? err.message : "Failed to load operational overview.");
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [fromDate, toDate]);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  return (
    <div className="space-y-5">
      {/* Header & Date Filters */}
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-slate-200 pb-4">
        <div>
          <h2 className="text-lg font-semibold text-navy-900">NDR Operational Overview</h2>
          <p className="mt-0.5 text-xs text-slate-600">
            Live database-backed counts separating operational actions from verified delivery outcomes.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <input
            type="date"
            value={fromDate}
            onChange={(e) => setFromDate(e.target.value)}
            aria-label="From date"
            className="rounded border border-slate-200 bg-white px-2.5 py-1.5 text-xs focus:border-brand-600 focus:outline-none"
          />
          <span className="text-slate-400">to</span>
          <input
            type="date"
            value={toDate}
            onChange={(e) => setToDate(e.target.value)}
            aria-label="To date"
            className="rounded border border-slate-200 bg-white px-2.5 py-1.5 text-xs focus:border-brand-600 focus:outline-none"
          />
          <button
            type="button"
            onClick={() => void load()}
            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2.5 py-1.5 font-medium text-navy-700 hover:bg-slate-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Apply
          </button>
        </div>
      </div>

      {error && (
        <div className="flex items-start gap-2.5 rounded border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
          <div>
            <p className="font-medium">Live operational data unavailable</p>
            <p className="mt-0.5 text-xs text-amber-800">{error}</p>
          </div>
        </div>
      )}

      {loading && !data && !error && (
        <div className="rounded border border-slate-200 bg-white px-5 py-8 text-center text-sm text-slate-500">
          Loading operational overview…
        </div>
      )}

      {data && (
        <>
          {/* Section A: Operational Pipeline & Actions */}
          <section className="rounded border border-slate-200 bg-white">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-2.5">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Operational Pipeline &amp; TMS Actions (Not Proof of Delivery)
              </h3>
              <button
                type="button"
                onClick={() => onNavigate("shipments")}
                className="inline-flex items-center gap-1 text-xs font-medium text-brand-700 hover:underline"
              >
                View shipments <ArrowRight className="h-3 w-3" />
              </button>
            </div>
            <div className="grid grid-cols-2 divide-x divide-y divide-slate-200 sm:grid-cols-4">
              {[
                { label: "Total Open NDRs", value: data.total_open_ndrs },
                { label: "Contacted Customers", value: data.contacted_customers },
                { label: "Awaiting Response", value: data.awaiting_customer_response },
                { label: "Resolved Conversations", value: data.resolved_conversations },
                { label: "Reattempts Scheduled", value: data.reattempts_scheduled },
                { label: "Address Updates", value: data.address_updates },
                { label: "Confirmed RTOs", value: data.confirmed_rtos },
                { label: "Opt-Outs", value: data.opt_outs },
              ].map((kpi) => (
                <div key={kpi.label} className="px-4 py-3">
                  <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
                    {kpi.label}
                  </p>
                  <p className="mt-1 font-mono text-2xl font-semibold text-navy-900">
                    {kpi.value}
                  </p>
                </div>
              ))}
            </div>
          </section>

          {/* Section B: Verified Delivery Outcomes (strictly separate!) */}
          <section className="rounded border border-slate-200 bg-white">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-2.5">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Verified Final Delivery Outcomes
              </h3>
              <StatusBadge label="TMS-Verified Only" tone="success" />
            </div>
            <div className="grid grid-cols-1 divide-y divide-slate-200 sm:grid-cols-3 sm:divide-x sm:divide-y-0">
              <div className="px-4 py-3">
                <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
                  Verified Delivered Shipments
                </p>
                <p className="mt-1 font-mono text-2xl font-semibold text-emerald-700">
                  {data.verified_delivered_shipments}
                </p>
                <p className="mt-0.5 text-[11px] text-slate-500">
                  Requires confirmed TMS <span className="font-mono">delivered_at</span>
                </p>
              </div>
              <div className="px-4 py-3">
                <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
                  Actual Reattempt Success Rate
                </p>
                <p className="mt-1 font-mono text-2xl font-semibold text-navy-900">
                  {fmtPct(data.metrics.actual_reattempt_success_rate_pct)}
                </p>
                <p className="mt-0.5 text-[11px] text-slate-500">
                  Delivered after reattempt ÷ scheduled reattempts
                </p>
              </div>
              <div className="px-4 py-3">
                <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
                  Active Human Takeovers
                </p>
                <p className="mt-1 font-mono text-2xl font-semibold text-amber-700">
                  {data.human_takeovers_active}
                </p>
                <p className="mt-0.5 text-[11px] text-slate-500">
                  AI &amp; reminders paused
                </p>
              </div>
            </div>
          </section>

          {/* Compact Rates Table */}
          <section className="rounded border border-slate-200 bg-white">
            <div className="border-b border-slate-200 px-4 py-2.5">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Key Rates &amp; Unit Economics
              </h3>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 font-semibold uppercase tracking-wide text-slate-500">
                    <th className="px-4 py-2">Metric</th>
                    <th className="px-4 py-2">Value</th>
                    <th className="px-4 py-2">Definition</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  <tr>
                    <td className="px-4 py-2.5 font-medium text-navy-900">Contact Rate</td>
                    <td className="px-4 py-2.5 font-mono">{fmtPct(data.metrics.contact_rate_pct)}</td>
                    <td className="px-4 py-2.5 text-slate-600">Outreach initiated ÷ conversations</td>
                  </tr>
                  <tr>
                    <td className="px-4 py-2.5 font-medium text-navy-900">Resolution Rate</td>
                    <td className="px-4 py-2.5 font-mono">{fmtPct(data.metrics.resolution_rate_pct)}</td>
                    <td className="px-4 py-2.5 text-slate-600">State &lsquo;resolved&rsquo; ÷ conversations</td>
                  </tr>
                  <tr>
                    <td className="px-4 py-2.5 font-medium text-navy-900">Reattempt Scheduling Rate</td>
                    <td className="px-4 py-2.5 font-mono">{fmtPct(data.metrics.reattempt_scheduling_rate_pct)}</td>
                    <td className="px-4 py-2.5 text-slate-600">Confirmed TMS reattempts ÷ NDR events</td>
                  </tr>
                  <tr>
                    <td className="px-4 py-2.5 font-medium text-navy-900">Confirmed RTO Rate</td>
                    <td className="px-4 py-2.5 font-mono">{fmtPct(data.metrics.confirmed_rto_rate_pct)}</td>
                    <td className="px-4 py-2.5 text-slate-600">Confirmed TMS RTO writes ÷ shipments</td>
                  </tr>
                  <tr>
                    <td className="px-4 py-2.5 font-medium text-navy-900">Median Resolution Time</td>
                    <td className="px-4 py-2.5 font-mono">
                      {data.metrics.median_resolution_time_minutes === null
                        ? "—"
                        : `${data.metrics.median_resolution_time_minutes} min`}
                    </td>
                    <td className="px-4 py-2.5 text-slate-600">Median (resolved_at − started_at)</td>
                  </tr>
                  <tr>
                    <td className="px-4 py-2.5 font-medium text-navy-900">Cost / Rescued Shipment (AI only)</td>
                    <td className="px-4 py-2.5 font-mono">{fmtInr(data.metrics.cost_per_rescued_shipment_inr)}</td>
                    <td className="px-4 py-2.5 text-slate-600">
                      Requires priced Gemini logs &amp; verified deliveries ({data.metrics.priced_ai_requests}/{data.metrics.total_ai_requests} priced)
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <p className="text-[11px] text-slate-500">{data.data_notice}</p>
        </>
      )}
    </div>
  );
};
