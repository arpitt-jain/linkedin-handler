import React from "react";

const VARIANT_MAP: Record<string, string> = {
  published: "bg-emerald-500/10 text-emerald-300 border-emerald-500/25",
  submitted: "bg-emerald-500/10 text-emerald-300 border-emerald-500/25",
  connected: "bg-emerald-500/10 text-emerald-300 border-emerald-500/25",
  granted: "bg-emerald-500/10 text-emerald-300 border-emerald-500/25",
  success: "bg-emerald-500/10 text-emerald-300 border-emerald-500/25",
  scheduled: "bg-blue-500/10 text-blue-300 border-blue-500/25",
  approved: "bg-blue-500/10 text-blue-300 border-blue-500/25",
  draft_ready: "bg-blue-500/10 text-blue-300 border-blue-500/25",
  draft: "bg-blue-500/10 text-blue-300 border-blue-500/25",
  analyzing: "bg-zinc-800 text-zinc-200 border-zinc-700",
  running: "bg-zinc-800 text-zinc-200 border-zinc-700",
  awaiting_confirmation: "bg-amber-500/10 text-amber-300 border-amber-500/25",
  publishing: "bg-amber-500/10 text-amber-300 border-amber-500/25",
  needs_review: "bg-amber-500/10 text-amber-300 border-amber-500/25",
  warning: "bg-amber-500/10 text-amber-300 border-amber-500/25",
  restricted_by_linkedin: "bg-amber-500/10 text-amber-300 border-amber-500/25",
  expired: "bg-amber-500/10 text-amber-300 border-amber-500/25",
  failed: "bg-rose-500/10 text-rose-300 border-rose-500/25",
  error: "bg-rose-500/10 text-rose-300 border-rose-500/25",
  missing: "bg-rose-500/10 text-rose-300 border-rose-500/25",
  disconnected: "bg-zinc-900 text-zinc-400 border-zinc-800",
  not_connected: "bg-zinc-900 text-zinc-400 border-zinc-800",
  not_configured: "bg-zinc-900 text-zinc-400 border-zinc-800",
  cancelled: "bg-zinc-900 text-zinc-400 border-zinc-800",
};

const LABEL_MAP: Record<string, string> = {
  analyzing: "Analysing",
  running: "Analysing",
  draft: "Draft Ready",
  draft_ready: "Draft Ready",
  awaiting_confirmation: "Awaiting Confirmation",
  publishing: "Publishing",
  published: "Published",
  failed: "Failed",
};

export const StatusPill: React.FC<{ value: string; label?: string }> = ({ value, label }) => {
  const cls = VARIANT_MAP[value] || "bg-zinc-900 text-zinc-300 border-zinc-800";
  const text = label || LABEL_MAP[value] || value.replaceAll("_", " ");
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded border px-2 py-0.5 text-[11px] font-medium capitalize ${cls}`}
    >
      {text}
    </span>
  );
};
