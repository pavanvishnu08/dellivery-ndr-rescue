import React, { useEffect, useState } from "react";
import { AlertCircle } from "lucide-react";
import { fetchOpsOverview } from "../services/opsService";
import type { OpsOverviewResponse } from "../types/ops";

export const AnalyticsPage: React.FC = () => {
  const [data, setData] = useState<OpsOverviewResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchOpsOverview(undefined, undefined, controller.signal)
      .then((resp) => setData(resp))
      .catch((err) => {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : "Failed to load metric definitions.");
        }
      });
    return () => controller.abort();
  }, []);

  return (
    <div className="space-y-5">
      <div className="border-b border-slate-200 pb-3">
        <h2 className="text-lg font-semibold text-navy-900">Metrics, Definitions &amp; Financial Policy</h2>
        <p className="mt-0.5 text-xs text-slate-600">
          Explicit measurement rules preventing inflated rescue rates or unverified cost claims.
        </p>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <div className="rounded border border-slate-200 bg-white p-4 text-xs text-slate-700 space-y-1.5">
        <p className="font-semibold text-navy-900">Core Reporting Guardrails</p>
        <ul className="list-disc space-y-1 pl-5">
          <li>A scheduled reattempt is an operational action, <strong>not</strong> a delivered shipment.</li>
          <li>A customer reply alone is <strong>not</strong> a resolved shipment.</li>
          <li>A TMS write success (HTTP 200) is <strong>not</strong> proof of final delivery.</li>
          <li>Only verified TMS delivery status (<span className="font-mono">delivered_at</span>) counts as delivered.</li>
          <li>The ₹10/rescued-shipment target is <strong>not</strong> claimed achieved until live Gemini billing, messaging spend, and verified delivery counts are measured.</li>
        </ul>
      </div>

      {data && (
        <div className="overflow-hidden rounded border border-slate-200 bg-white">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 font-semibold uppercase tracking-wide text-slate-500">
                  <th className="px-4 py-2.5">Metric</th>
                  <th className="px-4 py-2.5">Exact Formula</th>
                  <th className="px-4 py-2.5">Current DB Value</th>
                  <th className="px-4 py-2.5">Important Caveat</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {data.metrics.definitions.map((def) => {
                  const raw = data.metrics[def.key as keyof typeof data.metrics];
                  const display =
                    typeof raw === "number"
                      ? def.key.endsWith("_pct")
                        ? `${raw.toFixed(2)}%`
                        : def.key.endsWith("_inr")
                          ? `₹${raw.toFixed(4)}`
                          : `${raw} min`
                      : "— / Unmeasured";
                  return (
                    <tr key={def.key}>
                      <td className="px-4 py-3 font-medium text-navy-900">{def.label}</td>
                      <td className="px-4 py-3 font-mono text-[11px] text-slate-700">{def.formula}</td>
                      <td className="px-4 py-3 font-mono font-medium text-navy-900">{display}</td>
                      <td className="px-4 py-3 text-slate-600">{def.note}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
