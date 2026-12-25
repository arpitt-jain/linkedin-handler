import React from "react";
import { RefreshCw } from "lucide-react";
import { AuditEventList } from "../components/AuditEventList";
import { StatusPill } from "../components/StatusPill";
import type { DashboardSummary, NavPage } from "../types/desktop";

interface DashboardPageProps {
  data: DashboardSummary | null;
  loading: boolean;
  onRefresh: () => void;
  onNavigate: (page: NavPage) => void;
}

export const DashboardPage: React.FC<DashboardPageProps> = ({
  data,
  loading,
  onRefresh,
  onNavigate,
}) => {
  if (!data) {
    return (
      <div className="rounded-lg border border-zinc-800 bg-[#121215] p-8 text-center text-xs text-zinc-400">
        {loading ? "Loading workspace..." : "Unable to load dashboard summary."}
      </div>
    );
  }

  const failedTotal = data.failed_publications_count + data.failed_comments_count;

  const stats = [
    { label: "Posts Published", value: data.total_posts_published, page: "posts" as NavPage },
    { label: "Pending Drafts", value: data.pending_drafts_count ?? 0, page: "posts" as NavPage },
    { label: "Scheduled", value: data.scheduled_posts_count, page: "calendar" as NavPage },
    { label: "Certificates", value: data.certificates_processed, page: "certificates" as NavPage },
    { label: "GitHub Repos", value: data.github_projects_processed, page: "github" as NavPage },
    {
      label: "Failed Actions",
      value: failedTotal,
      page: "calendar" as NavPage,
      danger: failedTotal > 0,
    },
  ];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-zinc-800/80 pb-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-zinc-100">Overview</h1>
          <p className="mt-0.5 text-xs text-zinc-400">
            Account connectivity, local Ollama status, and publishing activity recorded by this application.
          </p>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-md border border-zinc-800 bg-[#141418] px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {/* System Status Strip */}
      <div className="grid gap-3 lg:grid-cols-2">
        <div className="flex items-center justify-between gap-4 rounded-lg border border-zinc-800 bg-[#121215] px-4 py-3.5">
          <div className="flex min-w-0 items-center gap-3">
            {data.account.profile_picture_url ? (
              <img
                src={data.account.profile_picture_url}
                alt={data.account.display_name || "LinkedIn"}
                className="h-9 w-9 shrink-0 rounded-full border border-zinc-700 object-cover"
              />
            ) : (
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-zinc-800 bg-zinc-900 text-xs font-semibold text-zinc-300">
                IN
              </div>
            )}
            <div className="min-w-0">
              <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                LinkedIn Account
              </div>
              <div className="truncate text-sm font-medium text-zinc-100">
                {data.account.connected
                  ? data.account.display_name || "Connected Member"
                  : data.account.token_expired || data.account.status === "expired"
                  ? "Session Expired"
                  : "Not Connected"}
              </div>
              <div className="truncate text-[11px] text-zinc-400">
                {data.account.connected && data.account.granted_scopes.length > 0
                  ? `Authorized scopes: ${data.account.granted_scopes.join(", ")}`
                  : data.account.reason}
              </div>
            </div>
          </div>
          <div className="flex shrink-0 flex-col items-end gap-1.5">
            <StatusPill
              value={data.account.connected ? "connected" : data.account.status}
              label={data.account.connected ? "CONNECTED" : undefined}
            />
            <button
              type="button"
              onClick={() => onNavigate("account")}
              className="text-[11px] text-zinc-400 underline-offset-2 hover:text-zinc-200 hover:underline"
            >
              Manage
            </button>
          </div>
        </div>

        <div className="flex items-center justify-between gap-4 rounded-lg border border-zinc-800 bg-[#121215] px-4 py-3.5">
          <div className="min-w-0">
            <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
              Standalone Local AI ({data.ollama.provider || "llama.cpp"})
            </div>
            <div className="mt-0.5 truncate font-mono text-sm font-medium text-zinc-100">
              {data.ollama.model_id || "No model installed"}
            </div>
            <div className="truncate text-[11px] text-zinc-400">{data.ollama.reason}</div>
          </div>
          <div className="flex shrink-0 flex-col items-end gap-1.5">
            <StatusPill
              value={data.ollama.available ? "connected" : "warning"}
              label={
                data.ollama.available
                  ? "AI Ready"
                  : data.ollama.state === "model_corrupted"
                  ? "Recovery Needed"
                  : "Setup Model"
              }
            />
            <button
              type="button"
              onClick={() => onNavigate("settings")}
              className="text-[11px] text-zinc-400 underline-offset-2 hover:text-zinc-200 hover:underline"
            >
              Configure
            </button>
          </div>
        </div>
      </div>

      {/* Compact Metric Row */}
      <div className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-zinc-800 bg-zinc-800 sm:grid-cols-3 lg:grid-cols-6">
        {stats.map((s) => (
          <button
            key={s.label}
            type="button"
            onClick={() => onNavigate(s.page)}
            className="bg-[#121215] px-4 py-3 text-left transition-colors hover:bg-[#17171b]"
          >
            <div className="text-[11px] font-medium text-zinc-500">{s.label}</div>
            <div
              className={`mt-1 font-mono text-xl font-semibold tabular-nums ${
                s.danger ? "text-rose-400" : "text-zinc-100"
              }`}
            >
              {s.value}
            </div>
          </button>
        ))}
      </div>

      {/* Recent Publications & Activity */}
      <div className="grid gap-5 lg:grid-cols-2">
        <div className="rounded-lg border border-zinc-800 bg-[#121215]">
          <div className="flex items-center justify-between border-b border-zinc-800 px-4 py-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
              Recent Publications &amp; Drafts
            </h2>
            <button
              type="button"
              onClick={() => onNavigate("posts")}
              className="text-[11px] text-zinc-400 hover:text-zinc-200"
            >
              View all
            </button>
          </div>
          {data.recent_posts.length === 0 ? (
            <div className="px-4 py-8 text-center text-xs text-zinc-500">
              No posts created yet. Upload a certificate, analyze a GitHub repository, or write a post.
            </div>
          ) : (
            <div className="divide-y divide-zinc-800/80">
              {data.recent_posts.map((post) => (
                <div key={post.id} className="px-4 py-3">
                  <div className="flex items-center justify-between gap-3">
                    <span className="min-w-0 truncate text-xs font-medium text-zinc-200">
                      {post.title || "Untitled Post"}
                    </span>
                    <StatusPill value={post.status} />
                  </div>
                  <p className="mt-1 line-clamp-2 text-[11px] text-zinc-400">{post.commentary}</p>
                  <div className="mt-1.5 flex items-center justify-between text-[11px] text-zinc-500">
                    <span className="capitalize">Source: {post.source_type}</span>
                    <span>{new Date(post.created_at).toLocaleString()}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-lg border border-zinc-800 bg-[#121215]">
          <div className="flex items-center justify-between border-b border-zinc-800 px-4 py-3">
            <div>
              <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
                Local Audit Activity
              </h2>
              <p className="mt-0.5 text-[11px] text-zinc-500">
                Append-only history. Older OAuth denials do not affect your active connection.
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate("settings")}
              className="text-[11px] text-zinc-400 hover:text-zinc-200"
            >
              Full log
            </button>
          </div>
          <div className="p-3">
            <AuditEventList
              events={data.recent_audit_events}
              account={data.account}
              compact
              maxHeightClass="max-h-72"
            />
          </div>
        </div>
      </div>
    </div>
  );
};
