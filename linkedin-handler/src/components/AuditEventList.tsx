import React, { useMemo, useState } from "react";
import { CheckCircle2, History } from "lucide-react";
import {
  extractAuditDetailSummary,
  filterAuditEvents,
  findLatestConnectedEventId,
  isHistoricalOAuthDenial,
  type AuditStatusFilter,
} from "../lib/audit";
import type { AuditEvent, LinkedInAccountStatus } from "../types/desktop";
import { StatusPill } from "./StatusPill";

interface AuditEventListProps {
  events: AuditEvent[];
  account?: LinkedInAccountStatus | null;
  compact?: boolean;
  maxHeightClass?: string;
  emptyText?: string;
}

const FILTERS: Array<{ id: AuditStatusFilter; label: string }> = [
  { id: "all", label: "All" },
  { id: "errors", label: "Errors" },
  { id: "successful", label: "Successful" },
];

export const AuditEventList: React.FC<AuditEventListProps> = ({
  events,
  account = null,
  compact = false,
  maxHeightClass = "max-h-80",
  emptyText = "No local audit events recorded yet.",
}) => {
  const [filter, setFilter] = useState<AuditStatusFilter>("all");

  const latestConnectedId = useMemo(() => findLatestConnectedEventId(events), [events]);
  const counts = useMemo(
    () => ({
      all: events.length,
      errors: filterAuditEvents(events, "errors").length,
      successful: filterAuditEvents(events, "successful").length,
    }),
    [events]
  );
  const filtered = useMemo(() => filterAuditEvents(events, filter), [events, filter]);

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex rounded-md border border-zinc-800 bg-[#0b0b0e] p-0.5 text-[11px]" role="tablist" aria-label="Audit history status filter">
          {FILTERS.map((item) => {
            const active = filter === item.id;
            return (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setFilter(item.id)}
                className={`rounded px-2.5 py-1 font-medium transition-colors ${
                  active
                    ? "bg-zinc-800 text-zinc-100"
                    : "text-zinc-400 hover:text-zinc-200"
                }`}
              >
                {item.label} ({counts[item.id]})
              </button>
            );
          })}
        </div>
        {counts.errors > 0 && account?.connected && (
          <span className="inline-flex items-center gap-1 text-[11px] text-zinc-400">
            <History className="h-3 w-3 text-zinc-500" />
            Prior OAuth denials are historical only
          </span>
        )}
      </div>

      {filtered.length === 0 ? (
        <div className="rounded-md border border-zinc-800/70 bg-[#0e0e11] px-4 py-6 text-center text-xs text-zinc-500">
          {events.length === 0 ? emptyText : "No audit events match this status filter."}
        </div>
      ) : (
        <div className={`space-y-1.5 overflow-y-auto pr-1 ${maxHeightClass}`}>
          {filtered.map((ev) => {
            const isLatestConnect = ev.id === latestConnectedId;
            const isHistoricalDenial = isHistoricalOAuthDenial(ev, events, account);
            const detailSummary = extractAuditDetailSummary(ev);

            return (
              <div
                key={ev.id}
                className={`rounded-md border px-3 py-2 text-xs ${
                  isLatestConnect
                    ? "border-emerald-500/35 bg-emerald-500/[0.06]"
                    : isHistoricalDenial
                    ? "border-zinc-800/70 bg-[#0c0c0f] opacity-85"
                    : "border-zinc-800/80 bg-[#0e0e11]"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-0 flex-wrap items-center gap-2">
                    {isLatestConnect && (
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
                    )}
                    <span className="truncate font-mono font-medium text-zinc-200">
                      {ev.action}
                    </span>
                    {!compact && (
                      <span className="text-zinc-500">
                        ({ev.resource_type}
                        {ev.resource_id ? `:${ev.resource_id.slice(0, 8)}` : ""})
                      </span>
                    )}
                    {isLatestConnect && (
                      <span className="rounded border border-emerald-500/30 bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300">
                        Latest Connection
                      </span>
                    )}
                    {isHistoricalDenial && (
                      <span className="rounded border border-zinc-700 bg-zinc-900 px-1.5 py-0.5 text-[10px] font-medium text-zinc-400">
                        Historical Event
                      </span>
                    )}
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    <StatusPill
                      value={isHistoricalDenial ? "cancelled" : ev.status}
                      label={isHistoricalDenial ? "Historical" : undefined}
                    />
                    <span className="font-mono text-[11px] text-zinc-500">
                      {compact
                        ? new Date(ev.created_at).toLocaleTimeString()
                        : new Date(ev.created_at).toLocaleString()}
                    </span>
                  </div>
                </div>

                {detailSummary && (
                  <p
                    className={`mt-1 text-[11px] leading-snug ${
                      isHistoricalDenial
                        ? "text-zinc-400"
                        : ev.status === "error"
                        ? "text-rose-300"
                        : isLatestConnect
                        ? "text-emerald-200/90"
                        : "text-zinc-400"
                    }`}
                  >
                    {isHistoricalDenial ? `Historical denial reason: ${detailSummary}` : detailSummary}
                  </p>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
