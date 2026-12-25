import React, { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Info, RotateCcw, Send, Sparkles } from "lucide-react";
import { ConfirmPublishModal } from "../components/ConfirmPublishModal";
import { StatusPill } from "../components/StatusPill";
import { desktopClient } from "../lib/api";
import type { CommentRecord, LinkedInAccountStatus } from "../types/desktop";

interface CommentsPageProps {
  account: LinkedInAccountStatus | null;
  onUpdated: () => Promise<void>;
}

const inputCls =
  "w-full rounded-md border border-zinc-800 bg-[#0c0c0e] px-3 py-2 text-xs text-zinc-100 placeholder:text-zinc-600 outline-none focus:border-zinc-500";

export const CommentsPage: React.FC<CommentsPageProps> = ({ account, onUpdated }) => {
  const [comments, setComments] = useState<CommentRecord[]>([]);
  const [selected, setSelected] = useState<CommentRecord | null>(null);

  const [postUrl, setPostUrl] = useState("");
  const [contextText, setContextText] = useState("");
  const [style, setStyle] = useState("thoughtful");
  const [perspective, setPerspective] = useState("");
  const [editBody, setEditBody] = useState("");

  const [busy, setBusy] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [formattedPreview, setFormattedPreview] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadComments = async () => {
    const list = await desktopClient.listComments();
    setComments(list);
    return list;
  };

  useEffect(() => {
    void loadComments();
  }, []);

  const selectComment = (c: CommentRecord) => {
    setSelected(c);
    setConfirmOpen(false);
    setEditBody(c.comment_text);
  };

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    setConfirmOpen(false);
    try {
      const created = await desktopClient.generateComment({
        post_url: postUrl.trim(),
        context_text: contextText.trim(),
        writing_style: style,
        user_perspective: perspective.trim(),
        auto_publish_if_enabled: false,
      });
      await loadComments();
      selectComment(created);
      setStatusMsg(
        created.status === "submitted"
          ? `Comment generated and auto-published (${created.linkedin_comment_urn || "confirmed"}).`
          : "Contextual comment draft generated."
      );
      await onUpdated();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleSave = async (approve: boolean) => {
    if (!selected) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const updated = await desktopClient.updateComment(selected.id, {
        comment_text: editBody.trim(),
        approve,
      });
      await loadComments();
      selectComment(updated);
      setStatusMsg(approve ? "Comment approved and ready to submit." : "Comment draft saved.");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handlePreparePublishDialog = async () => {
    if (!selected || !editBody.trim() || busy) return;
    setErrorMsg(null);
    try {
      const res = await desktopClient.formatPostPreview(editBody.trim());
      setFormattedPreview(res.formatted_text);
      setEditBody(res.formatted_text);
      setConfirmOpen(true);
    } catch (err) {
      setFormattedPreview(editBody.trim());
      setConfirmOpen(true);
      setErrorMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const handlePublish = async () => {
    if (!selected || busy) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await desktopClient.updateComment(selected.id, {
        comment_text: formattedPreview || editBody.trim(),
        approve: true,
      });
      const submitted = await desktopClient.publishComment(selected.id);
      await loadComments();
      selectComment(submitted);
      setConfirmOpen(false);
      setStatusMsg(`Comment published. URN: ${submitted.linkedin_comment_urn || "confirmed"}`);
      await onUpdated();
    } catch (err) {
      setConfirmOpen(false);
      setErrorMsg(err instanceof Error ? err.message : String(err));
      await loadComments();
      await onUpdated();
    } finally {
      setBusy(false);
    }
  };

  const handleRetry = async (id: string) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const submitted = await desktopClient.retryComment(id);
      await loadComments();
      selectComment(submitted);
      setStatusMsg(`Retry succeeded. Comment URN: ${submitted.linkedin_comment_urn || "confirmed"}`);
      await onUpdated();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
      await loadComments();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="border-b border-zinc-800/80 pb-4">
        <h1 className="text-xl font-semibold tracking-tight text-zinc-100">
          Comment Management
        </h1>
        <p className="mt-0.5 text-xs text-zinc-400">
          Generate contextual replies from a manual LinkedIn post URL and pasted context, edit, and submit via the official LinkedIn Comments API.
        </p>
      </div>

      {/* LinkedIn API Transparency Notice */}
      <div className="flex items-start gap-3 rounded-lg border border-zinc-800 bg-[#121215] p-3.5 text-xs text-zinc-300">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-400" />
        <div className="min-w-0 space-y-1">
          <div className="font-semibold text-zinc-100">Official LinkedIn API Scope Behavior</div>
          <p className="leading-relaxed text-zinc-400">
            LinkedIn restricts reading arbitrary feed posts (<code className="text-zinc-200">r_member_social</code> /{" "}
            <code className="text-zinc-200">r_member_social_feed</code>) to vetted Community Management partners.
            This desktop app never scrapes LinkedIn or uses browser automation: paste the target post URL/URN and context below.
            Publishing comments uses <code className="text-zinc-200">POST /rest/socialActions/{"{urn}"}/comments</code>{" "}
            ({account?.can_comment ? "w_member_social granted; some apps may require Community Management API approval for external post comments" : "connect LinkedIn first"}).
          </p>
        </div>
      </div>

      <form
        onSubmit={(e) => void handleGenerate(e)}
        className="rounded-lg border border-zinc-800 bg-[#121215] p-4 space-y-3"
      >
        <div className="grid gap-3 md:grid-cols-3">
          <div className="md:col-span-2">
            <label className="mb-1 block text-xs font-medium text-zinc-300">
              LinkedIn Post URL or URN *
            </label>
            <input
              required
              value={postUrl}
              onChange={(e) => setPostUrl(e.target.value)}
              placeholder="https://www.linkedin.com/posts/...-activity-7288001234567890123-... or urn:li:activity:..."
              className={inputCls}
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-zinc-300">Writing Style</label>
            <select
              value={style}
              onChange={(e) => setStyle(e.target.value)}
              className={inputCls}
            >
              <option value="thoughtful">Thoughtful</option>
              <option value="technical">Technical</option>
              <option value="supportive">Supportive</option>
              <option value="question">Curious / Question</option>
              <option value="concise">Concise</option>
            </select>
          </div>
        </div>

        <div>
          <label className="mb-1 block text-xs font-medium text-zinc-300">
            Post Context (paste the post content or summary) *
          </label>
          <textarea
            required
            rows={3}
            value={contextText}
            onChange={(e) => setContextText(e.target.value)}
            placeholder="Paste what the author posted so qwen3.5:4b can write a relevant, grounded reply..."
            className="w-full rounded-md border border-zinc-800 bg-[#0c0c0e] p-3 text-xs text-zinc-100 placeholder:text-zinc-600 outline-none focus:border-zinc-500"
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <input
            value={perspective}
            onChange={(e) => setPerspective(e.target.value)}
            placeholder="Optional: your angle or point to emphasize"
            className={`min-w-[240px] flex-1 ${inputCls}`}
          />
          <button
            type="submit"
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-md bg-zinc-100 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-white disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" />
            {busy ? "Generating..." : "Generate Contextual Comment"}
          </button>
        </div>
      </form>

      {statusMsg && (
        <div className="flex items-center gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2.5 text-xs text-emerald-200">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span className="min-w-0 break-words">{statusMsg}</span>
        </div>
      )}
      {errorMsg && (
        <div className="flex items-center gap-2 rounded-md border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span className="min-w-0 break-words">{errorMsg}</span>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-3">
        <div className="min-w-0 rounded-lg border border-zinc-800 bg-[#121215] p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
              Comment History
            </h2>
            <span className="font-mono text-[11px] text-zinc-500">{comments.length}</span>
          </div>
          {comments.length === 0 ? (
            <p className="py-6 text-center text-xs text-zinc-500">No comments drafted yet.</p>
          ) : (
            <div className="max-h-[480px] space-y-1.5 overflow-y-auto pr-1">
              {comments.map((c) => (
                <div
                  key={c.id}
                  onClick={() => selectComment(c)}
                  className={`cursor-pointer rounded-md border p-2.5 transition ${
                    selected?.id === c.id
                      ? "border-zinc-600 bg-zinc-800/80"
                      : "border-zinc-800/80 bg-[#0e0e11] hover:border-zinc-700"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-mono text-[11px] text-zinc-300">
                      {c.target_post_urn}
                    </span>
                    <StatusPill value={c.status} />
                  </div>
                  <p className="mt-1 line-clamp-2 text-xs text-zinc-400">{c.comment_text}</p>
                  {c.status === "failed" && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleRetry(c.id);
                      }}
                      className="mt-2 inline-flex items-center gap-1 rounded bg-rose-500/20 px-2 py-0.5 text-[11px] text-rose-200 hover:bg-rose-500/30"
                    >
                      <RotateCcw className="h-3 w-3" />
                      Retry
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="min-w-0 lg:col-span-2">
          {selected ? (
            <div className="rounded-lg border border-zinc-800 bg-[#121215] p-4 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800/80 pb-2.5">
                <div className="min-w-0">
                  <h3 className="text-sm font-semibold text-zinc-100">Edit &amp; Publish Comment</h3>
                  <div className="truncate font-mono text-[11px] text-zinc-500">
                    Target: {selected.target_post_urn}
                  </div>
                </div>
                <StatusPill value={confirmOpen ? "awaiting_confirmation" : selected.status} />
              </div>

              {selected.ai_options.length > 1 && (
                <div className="space-y-2">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                    AI Tone Alternatives
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {selected.ai_options.map((opt, idx) => (
                      <button
                        key={idx}
                        type="button"
                        disabled={selected.status === "submitted"}
                        onClick={() => setEditBody(opt.body)}
                        className="rounded-md border border-zinc-800 bg-[#0c0c0e] p-2.5 text-left text-xs hover:border-zinc-600 disabled:opacity-60"
                      >
                        <div className="font-semibold text-zinc-200">
                          {opt.title} ({opt.tone})
                        </div>
                        <div className="mt-1 line-clamp-2 text-zinc-400">{opt.body}</div>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <textarea
                rows={5}
                value={editBody}
                disabled={selected.status === "submitted"}
                onChange={(e) => setEditBody(e.target.value)}
                className="w-full rounded-md border border-zinc-800 bg-[#0c0c0e] p-3 text-xs leading-relaxed text-zinc-100 outline-none focus:border-zinc-500"
              />

              {selected.error_message && (
                <div className="rounded-md border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200 break-words">
                  {selected.error_message}
                </div>
              )}

              {selected.status === "submitted" ? (
                <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">
                  Submitted to LinkedIn &middot; URN:{" "}
                  <span className="font-mono break-all">{selected.linkedin_comment_urn}</span>
                </div>
              ) : (
                <div className="flex flex-wrap justify-end gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleSave(false)}
                    className="rounded-md border border-zinc-700 bg-[#141418] px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800"
                  >
                    Save Draft
                  </button>
                  <button
                    type="button"
                    disabled={busy || !editBody.trim()}
                    onClick={() => void handlePreparePublishDialog()}
                    className="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                  >
                    <Send className="h-3.5 w-3.5" />
                    Publish Comment
                  </button>
                </div>
              )}
            </div>
          ) : (
            <div className="rounded-lg border border-zinc-800 bg-[#121215] p-10 text-center text-xs text-zinc-500">
              Generate or select a comment draft to edit and publish.
            </div>
          )}
        </div>
      </div>
      <ConfirmPublishModal
        open={confirmOpen}
        title="Confirm Public LinkedIn Comment"
        subtitle={selected ? `Target Post URN: ${selected.target_post_urn}` : undefined}
        content={formattedPreview}
        busy={busy}
        confirmLabel="Confirm & Publish"
        onConfirm={() => void handlePublish()}
        onCancel={() => setConfirmOpen(false)}
      />
    </div>
  );
};
