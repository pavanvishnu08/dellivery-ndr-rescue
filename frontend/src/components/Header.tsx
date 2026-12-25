import React from "react";
import { Menu, RefreshCw } from "lucide-react";
import { StatusBadge } from "./StatusBadge";
import type { HealthCheckState } from "../types/health";

interface HeaderProps {
  title: string;
  onOpenMobileMenu: () => void;
  health: HealthCheckState & { refresh: () => void };
}

export const Header: React.FC<HeaderProps> = ({ title, onOpenMobileMenu, health }) => {
  let badgeLabel = "Checking API";
  let badgeTone: "success" | "warning" | "error" | "neutral" = "neutral";

  if (!health.loading) {
    if (health.error) {
      badgeLabel = "API Unreachable";
      badgeTone = "error";
    } else if (health.data?.database === "connected") {
      badgeLabel = "API + DB Online";
      badgeTone = "success";
    } else if (health.data?.status === "ok") {
      badgeLabel = "API Online (No DB)";
      badgeTone = "warning";
    } else {
      badgeLabel = "API Degraded";
      badgeTone = "warning";
    }
  }

  return (
    <header className="flex h-14 shrink-0 items-center justify-between border-b border-slate-200 bg-white px-4 sm:px-6">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          className="rounded border border-slate-200 p-1.5 text-slate-600 hover:bg-slate-50 lg:hidden"
          aria-label="Open navigation"
        >
          <Menu className="h-4 w-4" />
        </button>
        <h1 className="text-sm font-semibold text-navy-900 sm:text-base">{title}</h1>
      </div>

      <div className="flex items-center gap-2.5">
        <StatusBadge label={badgeLabel} tone={badgeTone} />
        <button
          type="button"
          onClick={health.refresh}
          disabled={health.loading}
          className="inline-flex items-center gap-1.5 rounded border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-navy-700 hover:bg-slate-50 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${health.loading ? "animate-spin" : ""}`} />
          <span className="hidden sm:inline">Refresh</span>
        </button>
      </div>
    </header>
  );
};
