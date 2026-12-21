import React from "react";

type BadgeTone = "success" | "warning" | "error" | "neutral";

interface StatusBadgeProps {
  label: string;
  tone: BadgeTone;
}

const TONE_CLASSES: Record<BadgeTone, string> = {
  success: "bg-emerald-50 text-emerald-800 border-emerald-200",
  warning: "bg-amber-50 text-amber-800 border-amber-200",
  error: "bg-red-50 text-red-800 border-red-200",
  neutral: "bg-slate-100 text-slate-700 border-slate-200",
};

const DOT_CLASSES: Record<BadgeTone, string> = {
  success: "bg-emerald-600",
  warning: "bg-amber-500",
  error: "bg-red-600",
  neutral: "bg-slate-400",
};

export const StatusBadge: React.FC<StatusBadgeProps> = ({ label, tone }) => {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-xs font-medium ${TONE_CLASSES[tone]}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${DOT_CLASSES[tone]}`} aria-hidden="true" />
      {label}
    </span>
  );
};
