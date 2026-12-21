import React from "react";
import {
  Activity,
  LayoutDashboard,
  MessageSquareText,
  PackageSearch,
  ShieldCheck,
  X,
} from "lucide-react";

interface NavItem {
  id: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  active?: boolean;
  planned?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { id: "overview", label: "Overview", icon: LayoutDashboard, active: true },
  { id: "ndr-queue", label: "NDR Queue", icon: PackageSearch, planned: true },
  { id: "conversations", label: "Conversations", icon: MessageSquareText, planned: true },
  { id: "audit-log", label: "Audit Timeline", icon: Activity, planned: true },
  { id: "opt-outs", label: "Compliance & Opt-Outs", icon: ShieldCheck, planned: true },
];

interface SidebarProps {
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({ mobileOpen, onCloseMobile }) => {
  const navContent = (
    <div className="flex h-full flex-col bg-white border-r border-slate-200">
      <div className="flex h-14 items-center justify-between border-b border-slate-200 px-5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-7 w-7 items-center justify-center rounded bg-brand-600 text-xs font-semibold text-white tracking-tight">
            DN
          </div>
          <div className="leading-tight">
            <p className="text-sm font-semibold text-navy-900">Dellivery</p>
            <p className="text-[11px] font-medium text-slate-500 uppercase tracking-wider">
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
          Operations
        </p>
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          if (item.active) {
            return (
              <div
                key={item.id}
                aria-current="page"
                className="flex items-center justify-between rounded border border-brand-100 bg-brand-50 px-2.5 py-2 text-sm font-medium text-brand-700"
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4 text-brand-600" />
                  {item.label}
                </span>
              </div>
            );
          }

          return (
            <div
              key={item.id}
              className="flex items-center justify-between rounded px-2.5 py-2 text-sm text-slate-500"
              title="Planned for upcoming milestone"
            >
              <span className="flex items-center gap-2.5">
                <Icon className="h-4 w-4 text-slate-400" />
                {item.label}
              </span>
              {item.planned && (
                <span className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-slate-400">
                  Day 2+
                </span>
              )}
            </div>
          );
        })}
      </nav>

      <div className="border-t border-slate-200 px-5 py-3.5 text-xs text-slate-500">
        <p className="font-medium text-navy-800">Pilot Foundation</p>
        <p className="mt-0.5 text-slate-400">v0.1.0 &middot; No TMS writes active</p>
      </div>
    </div>
  );

  return (
    <>
      <aside className="hidden w-60 shrink-0 lg:block">{navContent}</aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-900/30"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-50 w-64 max-w-[80vw]">{navContent}</aside>
        </div>
      )}
    </>
  );
};
