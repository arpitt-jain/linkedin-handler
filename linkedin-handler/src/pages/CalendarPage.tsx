import React, { useEffect, useState } from "react";
import { AlertCircle, Calendar as CalendarIcon, CheckCircle2, Clock, RotateCcw, XCircle } from "lucide-react";
import { StatusPill } from "../components/StatusPill";
import { desktopClient } from "../lib/api";
import type { CommentRecord, PostRecord } from "../types/desktop";

interface CalendarPageProps {
  onUpdated: () => Promise<void>;
}

export const CalendarPage: React.FC<CalendarPageProps> = ({ onUpdated }) => {
  const [posts, setPosts] = useState<PostRecord[]>([]);
  const [comments, setComments] = useState<CommentRecord[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const loadAll = async () => {
    const [p, c] = await Promise.all([desktopClient.listPosts(), desktopClient.listComments()]);
    setPosts(p);
    setComments(c);
  };

  useEffect(() => {
    void loadAll();
  }, []);

  const scheduled = posts
    .filter((p) => p.status === "scheduled")
    .sort((a, b) => (a.scheduled_at || "").localeCompare(b.scheduled_at || ""));
  const published = posts.filter((p) => p.status === "published");
  const failedPosts = posts.filter((p) => p.status === "failed");
  const failedComments = comments.filter((c) => c.status === "failed");

  const handleCancel = async (id: string) => {
    setBusyId(id);
    setFeedback(null);
    try {
      await desktopClient.cancelScheduledPost(id);
      await loadAll();
      await onUpdated();
      setFeedback({ kind: "ok", text: "Scheduled publication cancelled." });
    } catch (err) {
      setFeedback({ kind: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusyId(null);
    }
  };

  const handleRetryPost = async (post: PostRecord) => {
    setBusyId(post.id);
    setFeedback(null);
    try {
      const retried = await desktopClient.retryFailedPost(post.id, post.ambiguous_outcome);
      await loadAll();
      await onUpdated();
      setFeedback({
        kind: "ok",
        text: `Post published. URN: ${retried.linkedin_post_urn || "confirmed"}`,
      });
    } catch (err) {
      setFeedback({ kind: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusyId(null);
    }
  };

  const handleRetryComment = async (id: string) => {
    setBusyId(id);
    setFeedback(null);
    try {
      const retried = await desktopClient.retryComment(id);
      await loadAll();
      await onUpdated();
      setFeedback({
        kind: "ok",
        text: `Comment submitted. URN: ${retried.linkedin_comment_urn || "confirmed"}`,
      });
    } catch (err) {
      setFeedback({ kind: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-5">
      <div className="border-b border-zinc-800/80 pb-4">
        <h1 className="text-xl font-semibold tracking-tight text-zinc-100">
          Publishing Calendar &amp; History
        </h1>
        <p className="mt-0.5 text-xs text-zinc-400">
          Scheduled queue, confirmed LinkedIn publications, and recoverable failed actions.
        </p>
      </div>

      {feedback && (
        <div
          className={`flex items-center gap-2 rounded-md border px-3.5 py-2.5 text-xs ${
            feedback.kind === "ok"
              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-200"
              : "border-rose-500/30 bg-rose-500/10 text-rose-200"
          }`}
        >
          {feedback.kind === "ok" ? (
            <CheckCircle2 className="h-4 w-4 shrink-0" />
          ) : (
            <AlertCircle className="h-4 w-4 shrink-0" />
          )}
          <span className="min-w-0 break-words">{feedback.text}</span>
        </div>
      )}

      {/* Scheduled Queue */}
      <div className="rounded-lg border border-zinc-800 bg-[#121215] p-4 space-y-3">
        <div className="flex items-center justify-between border-b border-zinc-800/80 pb-2.5">
          <div className="flex items-center gap-2">
            <CalendarIcon className="h-4 w-4 text-zinc-400" />
            <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-200">
              Upcoming Scheduled Queue ({scheduled.length})
            </h2>
          </div>
        </div>
        {scheduled.length === 0 ? (
          <p className="py-4 text-xs text-zinc-500">
            No posts scheduled. Schedule any draft from the Post Manager.
          </p>
        ) : (
          <div className="space-y-2">
            {scheduled.map((p) => (
              <div
                key={p.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-zinc-800 bg-[#0e0e11] p-3"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <Clock className="h-3.5 w-3.5 shrink-0 text-zinc-400" />
                    <span className="font-mono text-xs font-medium text-zinc-200">
                      {p.scheduled_at ? new Date(p.scheduled_at).toLocaleString() : "Pending"}
                    </span>
                    <StatusPill value={p.status} />
                  </div>
                  <div className="mt-1 truncate text-xs font-medium text-zinc-300">
                    {p.title || "Post"}
                  </div>
                  <p className="mt-0.5 line-clamp-1 text-[11px] text-zinc-500">{p.commentary}</p>
                </div>
                <button
                  type="button"
                  disabled={busyId === p.id}
                  onClick={() => void handleCancel(p.id)}
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-zinc-700 bg-[#141418] px-3 py-1.5 text-xs text-zinc-300 hover:bg-zinc-800 disabled:opacity-50"
                >
                  <XCircle className="h-3.5 w-3.5" />
                  Cancel
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Failed Actions */}
      {(failedPosts.length > 0 || failedComments.length > 0) && (
        <div className="rounded-lg border border-rose-500/30 bg-[#121215] p-4 space-y-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-rose-300">
            Failed Actions ({failedPosts.length + failedComments.length})
          </h2>
          <div className="space-y-2">
            {failedPosts.map((p) => (
              <div
                key={p.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-rose-500/30 bg-[#0e0e11] p-3"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-semibold text-zinc-100">{p.title || "Post"}</span>
                    <StatusPill value="failed" />
                    {p.ambiguous_outcome && (
                      <span className="rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[10px] text-amber-300">
                        Check LinkedIn before retry (5xx/timeout)
                      </span>
                    )}
                  </div>
                  <div className="mt-1 break-words text-xs text-rose-300">{p.error_message}</div>
                </div>
                <button
                  type="button"
                  disabled={busyId === p.id}
                  onClick={() => void handleRetryPost(p)}
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-md bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-500 disabled:opacity-50"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  {p.ambiguous_outcome ? "Verify & Retry" : "Retry"}
                </button>
              </div>
            ))}
            {failedComments.map((c) => (
              <div
                key={c.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-rose-500/30 bg-[#0e0e11] p-3"
              >
                <div className="min-w-0 flex-1">
                  <div className="truncate font-mono text-[11px] text-zinc-300">
                    {c.target_post_urn}
                  </div>
                  <div className="mt-1 break-words text-xs text-rose-300">{c.error_message}</div>
                </div>
                <button
                  type="button"
                  disabled={busyId === c.id}
                  onClick={() => void handleRetryComment(c.id)}
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-md bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-500 disabled:opacity-50"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  Retry Comment
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Published History */}
      <div className="rounded-lg border border-zinc-800 bg-[#121215] p-4 space-y-3">
        <div className="border-b border-zinc-800/80 pb-2.5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-200">
            Published History ({published.length})
          </h2>
        </div>
        {published.length === 0 ? (
          <p className="py-4 text-xs text-zinc-500">No posts published by LinkedIn Handler yet.</p>
        ) : (
          <div className="divide-y divide-zinc-800/70">
            {published.map((p) => (
              <div key={p.id} className="py-3 first:pt-1 last:pb-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-zinc-100">{p.title || "Post"}</span>
                  <div className="flex items-center gap-2">
                    <StatusPill value={p.source_type} />
                    <StatusPill value={p.status} />
                  </div>
                </div>
                <p className="mt-1 line-clamp-2 text-xs text-zinc-400">{p.commentary}</p>
                <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-zinc-500">
                  <span className="font-mono text-emerald-400 break-all">
                    {p.linkedin_post_urn}
                  </span>
                  <span className="font-mono">
                    {p.published_at ? new Date(p.published_at).toLocaleString() : ""}
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
