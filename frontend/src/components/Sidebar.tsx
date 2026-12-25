import React from "react";
import {
  BarChart3,
  LayoutDashboard,
  MessageSquareText,
  PackageSearch,
  X,
} from "lucide-react";
import type { ConsoleRoute } from "../types/ops";

interface NavItem {
  id: ConsoleRoute;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}

const NAV_ITEMS: NavItem[] = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "shipments", label: "NDR Shipments", icon: PackageSearch },
  { id: "conversations", label: "Conversations", icon: MessageSquareText },
  { id: "analytics", label: "Metrics & Definitions", icon: BarChart3 },
];

interface SidebarProps {
  activeRoute: ConsoleRoute;
  onSelectRoute: (route: ConsoleRoute) => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  activeRoute,
  onSelectRoute,
  mobileOpen,
  onCloseMobile,
}) => {
  const navContent = (
    <div className="flex h-full flex-col border-r border-slate-200 bg-white">
      <div className="flex h-14 items-center justify-between border-b border-slate-200 px-5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-7 w-7 items-center justify-center rounded bg-brand-600 text-xs font-semibold tracking-tight text-white">
            DN
          </div>
          <div className="leading-tight">
            <p className="text-sm font-semibold text-navy-900">Dellivery</p>
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
              NDR Rescue
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={onCloseMobile}
          className="rounded p-1 text-slate-500 hover:bg-slate-100 hover:text-slate-800 lg:hidden"
          aria-label="Close navigation"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <nav className="flex-1 space-y-1 px-3 py-4" aria-label="Primary navigation">
        <p className="px-2 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Operations Console
        </p>
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const isActive = activeRoute === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                onSelectRoute(item.id);
                onCloseMobile();
              }}
              aria-current={isActive ? "page" : undefined}
              className={`flex w-full items-center gap-2.5 rounded px-2.5 py-2 text-left text-sm transition-colors ${
                isActive
                  ? "border border-brand-100 bg-brand-50 font-medium text-brand-700"
                  : "border border-transparent text-slate-600 hover:bg-slate-50 hover:text-navy-900"
              }`}
            >
              <Icon className={`h-4 w-4 ${isActive ? "text-brand-600" : "text-slate-400"}`} />
              {item.label}
            </button>
          );
        })}
      </nav>

      <div className="border-t border-slate-200 px-5 py-3.5 text-xs text-slate-500">
        <p className="font-medium text-navy-800">Operations Console</p>
        <p className="mt-0.5 text-slate-400">v0.5.0 &middot; Live DB-backed metrics</p>
      </div>
    </div>
  );

  return (
    <>
      <aside className="hidden w-56 shrink-0 lg:block">{navContent}</aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-900/30"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-50 w-60 max-w-[80vw]">{navContent}</aside>
        </div>
      )}
    </>
  );
};
