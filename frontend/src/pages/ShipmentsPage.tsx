import React, { useCallback, useEffect, useState } from "react";
import { AlertCircle, ChevronLeft, ChevronRight, Search } from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { fetchShipments } from "../services/opsService";
import type { PaginatedShipmentsResponse, ShipmentQueryParams } from "../types/ops";

interface ShipmentsPageProps {
  onSelectAwb: (awb: string) => void;
}

const REASON_OPTIONS = [
  "CUSTOMER_NOT_REACHABLE",
  "ADDRESS_ISSUE",
  "FUTURE_DELIVERY_REQUESTED",
  "CUSTOMER_REFUSED",
  "COD_NOT_READY",
];

const CONV_STATES = [
  "initiated",
  "awaiting_customer",
  "awaiting_details",
  "awaiting_confirmation",
  "action_pending",
  "resolved",
  "closed",
  "human_takeover",
  "opted_out",
];

export const ShipmentsPage: React.FC<ShipmentsPageProps> = ({ onSelectAwb }) => {
  const [filters, setFilters] = useState<ShipmentQueryParams>({
    page: 1,
    per_page: 20,
    sort_by: "last_activity",
    sort_dir: "desc",
  });
  const [searchInput, setSearchInput] = useState("");
  const [data, setData] = useState<PaginatedShipmentsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const resp = await fetchShipments(filters, signal);
        setData(resp);
      } catch (err) {
        if (signal?.aborted) return;
        setData(null);
        setError(err instanceof Error ? err.message : "Failed to load NDR shipments.");
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [filters]
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const updateFilter = (patch: Partial<ShipmentQueryParams>) => {
    setFilters((prev) => ({ ...prev, ...patch, page: patch.page ?? 1 }));
  };

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    updateFilter({ search: searchInput.trim() || undefined });
  };

  const toggleSort = (col: "awb" | "last_activity" | "status" | "reason_code") => {
    setFilters((prev) => ({
      ...prev,
      sort_by: col,
      sort_dir: prev.sort_by === col && prev.sort_dir === "desc" ? "asc" : "desc",
      page: 1,
    }));
  };

  return (
    <div className="space-y-4">
      <div className="border-b border-slate-200 pb-3">
        <h2 className="text-lg font-semibold text-navy-900">NDR Shipments</h2>
        <p className="mt-0.5 text-xs text-slate-600">
          Live database records with masked customer references. Click any AWB for conversation, timeline, and actions.
        </p>
      </div>

      {/* Filters toolbar */}
      <div className="rounded border border-slate-200 bg-white p-3.5 space-y-2.5">
        <form onSubmit={handleSearch} className="flex flex-wrap gap-2">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search AWB, brand, city, pincode…"
              className="w-full rounded border border-slate-200 py-1.5 pl-8 pr-3 text-xs focus:border-brand-600 focus:outline-none"
            />
          </div>
          <button
            type="submit"
            className="rounded bg-brand-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-brand-700"
          >
            Search
          </button>
          <button
            type="button"
            onClick={() => {
              setSearchInput("");
              setFilters({ page: 1, per_page: 20, sort_by: "last_activity", sort_dir: "desc" });
            }}
            className="rounded border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
          >
            Reset
          </button>
        </form>

        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
          <select
            aria-label="Filter by NDR reason"
            value={filters.reason_code || ""}
            onChange={(e) => updateFilter({ reason_code: e.target.value || undefined })}
            className="rounded border border-slate-200 bg-white px-2 py-1.5 text-xs"
          >
            <option value="">All reasons</option>
            {REASON_OPTIONS.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by shipment status"
            value={filters.shipment_status || ""}
            onChange={(e) => updateFilter({ shipment_status: e.target.value || undefined })}
            className="rounded border border-slate-200 bg-white px-2 py-1.5 text-xs"
          >
            <option value="">All shipment statuses</option>
            <option value="NDR">NDR</option>
            <option value="REATTEMPT_SCHEDULED">REATTEMPT_SCHEDULED</option>
            <option value="ADDRESS_UPDATED">ADDRESS_UPDATED</option>
            <option value="RTO_INITIATED">RTO_INITIATED</option>
            <option value="DELIVERED">DELIVERED</option>
          </select>

          <select
            aria-label="Filter by conversation status"
            value={filters.conversation_status || ""}
            onChange={(e) => updateFilter({ conversation_status: e.target.value || undefined })}
            className="rounded border border-slate-200 bg-white px-2 py-1.5 text-xs"
          >
            <option value="">All conv statuses</option>
            {CONV_STATES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by language"
            value={filters.language || ""}
            onChange={(e) => updateFilter({ language: e.target.value || undefined })}
            className="rounded border border-slate-200 bg-white px-2 py-1.5 text-xs"
          >
            <option value="">All languages</option>
            <option value="en">English (en)</option>
            <option value="hinglish">Hinglish</option>
            <option value="hi">Hindi (hi)</option>
            <option value="ta">Tamil (ta)</option>
          </select>

          <label className="flex items-center gap-1.5 rounded border border-slate-200 px-2.5 py-1.5 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={filters.human_takeover === true}
              onChange={(e) =>
                updateFilter({ human_takeover: e.target.checked ? true : undefined })
              }
            />
            Human takeover
          </label>

          <label className="flex items-center gap-1.5 rounded border border-slate-200 px-2.5 py-1.5 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={filters.opted_out === true}
              onChange={(e) => updateFilter({ opted_out: e.target.checked ? true : undefined })}
            />
            Opted out
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
          <span>Activity date:</span>
          <input
            type="date"
            value={filters.date_from || ""}
            onChange={(e) => updateFilter({ date_from: e.target.value || undefined })}
            aria-label="Activity from date"
            className="rounded border border-slate-200 px-2 py-1 text-xs"
          />
          <span>to</span>
          <input
            type="date"
            value={filters.date_to || ""}
            onChange={(e) => updateFilter({ date_to: e.target.value || undefined })}
            aria-label="Activity to date"
            className="rounded border border-slate-200 px-2 py-1 text-xs"
          />
        </div>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Table */}
      <div className="overflow-hidden rounded border border-slate-200 bg-white">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 font-semibold uppercase tracking-wide text-slate-500">
                <th className="px-3.5 py-2.5">
                  <button type="button" onClick={() => toggleSort("awb")} className="hover:text-navy-900">
                    AWB
                  </button>
                </th>
                <th className="px-3.5 py-2.5">Customer</th>
                <th className="px-3.5 py-2.5">
                  <button type="button" onClick={() => toggleSort("reason_code")} className="hover:text-navy-900">
                    NDR Reason
                  </button>
                </th>
                <th className="px-3.5 py-2.5">Lang</th>
                <th className="px-3.5 py-2.5">
                  <button type="button" onClick={() => toggleSort("status")} className="hover:text-navy-900">
                    Shipment Status
                  </button>
                </th>
                <th className="px-3.5 py-2.5">Conv Status</th>
                <th className="px-3.5 py-2.5">
                  <button type="button" onClick={() => toggleSort("last_activity")} className="hover:text-navy-900">
                    Last Activity
                  </button>
                </th>
                <th className="px-3.5 py-2.5">Operator</th>
                <th className="px-3.5 py-2.5">Next Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {loading && (
                <tr>
                  <td colSpan={9} className="px-4 py-8 text-center text-slate-500">
                    Loading shipments…
                  </td>
                </tr>
              )}
              {!loading && data && data.items.length === 0 && (
                <tr>
                  <td colSpan={9} className="px-4 py-8 text-center text-slate-500">
                    No NDR shipments match the selected filters.
                  </td>
                </tr>
              )}
              {!loading &&
                data?.items.map((row) => (
                  <tr key={row.awb} className="hover:bg-slate-50">
                    <td className="px-3.5 py-2.5">
                      <button
                        type="button"
                        onClick={() => onSelectAwb(row.awb)}
                        className="font-mono font-semibold text-brand-700 hover:underline"
                      >
                        {row.awb}
                      </button>
                      <div className="text-[11px] text-slate-500">{row.brand}</div>
                    </td>
                    <td className="px-3.5 py-2.5 text-slate-600">{row.customer_masked}</td>
                    <td className="px-3.5 py-2.5 text-navy-800">{row.ndr_reason || "—"}</td>
                    <td className="px-3.5 py-2.5 uppercase text-slate-600">
                      {row.language || "—"}
                    </td>
                    <td className="px-3.5 py-2.5">
                      <StatusBadge
                        label={row.shipment_status}
                        tone={
                          row.shipment_status === "DELIVERED"
                            ? "success"
                            : row.opted_out
                              ? "error"
                              : "neutral"
                        }
                      />
                    </td>
                    <td className="px-3.5 py-2.5">
                      {row.conversation_status ? (
                        <StatusBadge
                          label={row.conversation_status.replace(/_/g, " ")}
                          tone={
                            row.opted_out
                              ? "error"
                              : row.human_takeover_active
                                ? "warning"
                                : row.conversation_status === "resolved"
                                  ? "success"
                                  : "neutral"
                          }
                        />
                      ) : (
                        <span className="text-slate-400">Not started</span>
                      )}
                    </td>
                    <td className="px-3.5 py-2.5 font-mono text-[11px] text-slate-600">
                      {new Date(row.last_activity).toLocaleString()}
                    </td>
                    <td className="px-3.5 py-2.5 text-slate-600">
                      {row.assigned_operator || "—"}
                    </td>
                    <td className="px-3.5 py-2.5 text-slate-700">{row.recommended_next_action}</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        {data && (
          <div className="flex items-center justify-between border-t border-slate-200 bg-slate-50 px-4 py-2 text-xs text-slate-600">
            <span>
              Total: <strong className="text-navy-900">{data.total}</strong> &middot; Page{" "}
              {data.page} of {data.total_pages}
            </span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={data.page <= 1}
                onClick={() => updateFilter({ page: data.page - 1 })}
                className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 hover:bg-slate-100 disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Prev
              </button>
              <button
                type="button"
                disabled={data.page >= data.total_pages}
                onClick={() => updateFilter({ page: data.page + 1 })}
                className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 hover:bg-slate-100 disabled:opacity-40"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
