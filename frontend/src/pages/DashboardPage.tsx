import React from "react";
import { AlertCircle, CheckCircle2, Database, Server } from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { API_BASE_URL } from "../services/api";
import type { DatabaseStatus, HealthCheckState } from "../types/health";

interface DashboardPageProps {
  health: HealthCheckState & { refresh: () => void };
}

function dbBadgeProps(status: DatabaseStatus): {
  label: string;
  tone: "success" | "warning" | "error";
} {
  if (status === "connected") {
    return { label: "Connected", tone: "success" };
  }
  if (status === "not_configured") {
    return { label: "Not Configured", tone: "warning" };
  }
  return { label: "Unreachable", tone: "error" };
}

const PILOT_TARGETS = [
  { metric: "RTO Rate", target: "Below 24%", baseline: "31% baseline (client brief)" },
  { metric: "Reattempt Success", target: "Above 70%", baseline: "Measured on delivered orders only" },
  { metric: "Median Resolution Time", target: "Under 2 hours", baseline: "Attempted timestamp to resolution" },
  { metric: "Cost per Rescued Shipment", target: "Below ₹10", baseline: "Subject to actual measured spend" },
];

const UPCOMING_MODULES = [
  {
    name: "TMS NDR Feed Ingestion",
    detail: "Paginated polling (50/page), <=30 req/min rate limiter, retry policy",
    stage: "Day 2",
  },
  {
    name: "Multilingual Conversation Engine",
    detail: "English, Hindi, Hinglish, and Tamil intent extraction with PII redaction",
    stage: "Day 2+",
  },
  {
    name: "Deterministic Action Validator",
    detail: "Enforces date window, Sunday exclusion, pincode check, and confirmation",
    stage: "Day 2+",
  },
  {
    name: "Desk Takeover & Queue Console",
    detail: "Live conversation inspection, single reminder handoff, append-only timeline",
    stage: "Day 3+",
  },
];

export const DashboardPage: React.FC<DashboardPageProps> = ({ health }) => {
  return (
    <div className="space-y-6">
      <div className="border-b border-slate-200 pb-4">
        <h2 className="text-lg font-semibold text-navy-900">System Foundation Status</h2>
        <p className="mt-1 text-sm text-slate-600">
          Day 1 platform shell connected to the FastAPI backend health endpoint. No live
          operational metrics or TMS writes are displayed until ingestion is enabled.
        </p>
      </div>

      {/* Live Backend Health Panel */}
      <section className="rounded border border-slate-200 bg-white">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-5 py-3.5">
          <div className="flex items-center gap-2">
            <Server className="h-4 w-4 text-brand-600" />
            <h3 className="text-sm font-semibold text-navy-900">Backend Connectivity</h3>
          </div>
          <span className="font-mono text-xs text-slate-500">GET {API_BASE_URL}/health</span>
        </div>

        <div className="px-5 py-4">
          {health.loading && !health.data && (
            <p className="text-sm text-slate-500">Checking backend health endpoint…</p>
          )}

          {health.error && (
            <div className="flex items-start gap-2.5 rounded border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
              <div>
                <p className="font-medium">Unable to reach the backend service</p>
                <p className="mt-0.5 text-xs text-red-700">{health.error}</p>
              </div>
            </div>
          )}

          {health.data && (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded border border-slate-200 bg-slate-50 px-3.5 py-3">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  API Status
                </p>
                <div className="mt-1.5 flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                  <span className="text-sm font-semibold text-navy-900 uppercase">
                    {health.data.status}
                  </span>
                </div>
                {health.latencyMs !== null && (
                  <p className="mt-1 text-xs text-slate-500">Latency: {health.latencyMs} ms</p>
                )}
              </div>

              <div className="rounded border border-slate-200 bg-slate-50 px-3.5 py-3">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Service
                </p>
                <p className="mt-1.5 text-sm font-semibold text-navy-900">
                  {health.data.service}
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  v{health.data.version} &middot; {health.data.environment}
                </p>
              </div>

              <div className="rounded border border-slate-200 bg-slate-50 px-3.5 py-3">
                <p className="flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  <Database className="h-3 w-3" />
                  Database
                </p>
                <div className="mt-1.5">
                  <StatusBadge {...dbBadgeProps(health.data.database)} />
                </div>
                <p className="mt-1 text-xs text-slate-500">PostgreSQL readiness probe</p>
              </div>

              <div className="rounded border border-slate-200 bg-slate-50 px-3.5 py-3">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Last Checked
                </p>
                <p className="mt-1.5 font-mono text-xs font-medium text-navy-800">
                  {new Date(health.data.timestamp).toLocaleString()}
                </p>
                <p className="mt-1 text-xs text-slate-500">Server UTC timestamp</p>
              </div>
            </div>
          )}
        </div>
      </section>

      {/* Pilot Targets vs Current Measurement Status (No Fake Operational Metrics) */}
      <section className="rounded border border-slate-200 bg-white">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h3 className="text-sm font-semibold text-navy-900">
            Pilot Targets &amp; Measurement Status
          </h3>
          <p className="mt-0.5 text-xs text-slate-500">
            Scheduled re-attempts are tracked separately from successfully delivered shipments.
          </p>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <th className="px-5 py-2.5">Metric</th>
                <th className="px-5 py-2.5">Target</th>
                <th className="px-5 py-2.5">Basis / Definition</th>
                <th className="px-5 py-2.5">Live Value</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {PILOT_TARGETS.map((row) => (
                <tr key={row.metric} className="hover:bg-slate-50/70">
                  <td className="px-5 py-3 font-medium text-navy-900">{row.metric}</td>
                  <td className="px-5 py-3 text-brand-700 font-medium">{row.target}</td>
                  <td className="px-5 py-3 text-slate-600">{row.baseline}</td>
                  <td className="px-5 py-3">
                    <StatusBadge label="Pending live data" tone="neutral" />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Upcoming Modules */}
      <section className="rounded border border-slate-200 bg-white">
        <div className="border-b border-slate-200 px-5 py-3.5">
          <h3 className="text-sm font-semibold text-navy-900">Queued Platform Modules</h3>
        </div>
        <div className="divide-y divide-slate-200">
          {UPCOMING_MODULES.map((mod) => (
            <div
              key={mod.name}
              className="flex flex-col justify-between gap-2 px-5 py-3 sm:flex-row sm:items-center"
            >
              <div>
                <p className="text-sm font-medium text-navy-900">{mod.name}</p>
                <p className="text-xs text-slate-500">{mod.detail}</p>
              </div>
              <StatusBadge label={mod.stage} tone="neutral" />
            </div>
          ))}
        </div>
      </section>
    </div>
  );
};
