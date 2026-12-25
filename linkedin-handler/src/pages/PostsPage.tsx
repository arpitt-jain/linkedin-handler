import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  Paperclip,
  RotateCcw,
  Send,
  Sparkles,
  Trash2,
} from "lucide-react";
import { ConfirmPublishModal } from "../components/ConfirmPublishModal";
import { StatusPill } from "../components/StatusPill";
import { desktopClient } from "../lib/api";
import type { PostRecord } from "../types/desktop";

interface PostsPageProps {
  onUpdated: () => Promise<void>;
}

const inputCls =
  "w-full rounded-md border border-zinc-800 bg-[#0c0c0e] px-3 py-2 text-xs text-zinc-100 placeholder:text-zinc-600 outline-none focus:border-zinc-500";

export const PostsPage: React.FC<PostsPageProps> = ({ onUpdated }) => {
  const [posts, setPosts] = useState<PostRecord[]>([]);
  const [filter, setFilter] = useState<string>("all");
  const [selected, setSelected] = useState<PostRecord | null>(null);

  // Composer state
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [aiTopic, setAiTopic] = useState("");
  const [aiFormat, setAiFormat] = useState("technical");
  const [aiNotes, setAiNotes] = useState("");
  const [scheduleInput, setScheduleInput] = useState("");

  const [busy, setBusy] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [formattedPreview, setFormattedPreview] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadPosts = async () => {
    const list = await desktopClient.listPosts();
    setPosts(list);
    return list;
  };

  useEffect(() => {
    void loadPosts();
  }, []);

  const selectPost = (post: PostRecord) => {
    setSelected(post);
    setConfirmOpen(false);
    setTitle(post.title);
    setBody(post.commentary);
  };

  const handleCreateManual = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const created = await desktopClient.createManualPost({
        title: title.trim() || "LinkedIn Post",
        commentary: body.trim(),
        hashtags: [],
      });
      await loadPosts();
      selectPost(created);
      setStatusMsg("Manual post saved as draft.");
      await onUpdated();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleGenerateAi = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const generated = await desktopClient.generateAiPost({
        topic: aiTopic.trim(),
        post_format: aiFormat,
        user_notes: aiNotes.trim(),
      });
      await loadPosts();
      selectPost(generated);
      setStatusMsg("AI post draft generated with Ollama.");
      await onUpdated();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleSaveEdit = async () => {
    if (!selected) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const updated = await desktopClient.updatePost(selected.id, {
        title: title.trim(),
        commentary: body.trim(),
      });
      await loadPosts();
      selectPost(updated);
      setStatusMsg("Draft changes saved.");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleAttachMedia = async () => {
    if (!selected) return;
    const picked = await desktopClient.pickFile("Attach Image or PDF Document", [
      { name: "LinkedIn Media", extensions: ["png", "jpg", "jpeg", "webp", "gif", "pdf"] },
    ]);
    if (!picked) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const updated = await desktopClient.attachPostMediaPath(selected.id, picked.filePath);
      await loadPosts();
      selectPost(updated);
      setStatusMsg(`Attached ${updated.media_filename}.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleRemoveMedia = async () => {
    if (!selected) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const updated = await desktopClient.removePostMedia(selected.id);
      await loadPosts();
      selectPost(updated);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handlePreparePublishDialog = async () => {
    if (!selected || !body.trim() || busy) return;
    setErrorMsg(null);
    try {
      const res = await desktopClient.formatPostPreview(body.trim());
      setFormattedPreview(res.formatted_text);
      setBody(res.formatted_text);
      setConfirmOpen(true);
    } catch (err) {
      setFormattedPreview(body.trim());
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
      const pub = await desktopClient.publishPost(selected.id, formattedPreview || body.trim());
      await loadPosts();
      selectPost(pub);
      setConfirmOpen(false);
      setStatusMsg(`Published to LinkedIn. URN: ${pub.linkedin_post_urn || "confirmed"}`);
      await onUpdated();
    } catch (err) {
      setConfirmOpen(false);
      setErrorMsg(err instanceof Error ? err.message : String(err));
      await loadPosts();
      await onUpdated();
    } finally {
      setBusy(false);
    }
  };

  const handleDiscard = async () => {
    if (!selected || busy) return;
    setBusy(true);
    setErrorMsg(null);
    setConfirmOpen(false);
    try {
      await desktopClient.discardPost(selected.id);
      setSelected(null);
      setTitle("");
      setBody("");
      setStatusMsg("Post draft discarded.");
      await loadPosts();
      await onUpdated();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleSchedule = async () => {
    if (!selected || !scheduleInput) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const iso = new Date(scheduleInput).toISOString();
      const sched = await desktopClient.schedulePost(selected.id, iso, body.trim());
      await loadPosts();
      selectPost(sched);
      setStatusMsg(`Scheduled for ${new Date(sched.scheduled_at || iso).toLocaleString()}.`);
      await onUpdated();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleCancelSchedule = async (id: string) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const cancelled = await desktopClient.cancelScheduledPost(id);
      await loadPosts();
      selectPost(cancelled);
      await onUpdated();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleRetry = async (post: PostRecord) => {
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const retried = await desktopClient.retryFailedPost(post.id, post.ambiguous_outcome);
      await loadPosts();
      selectPost(retried);
      setStatusMsg(`Retry succeeded. Post URN: ${retried.linkedin_post_urn || "confirmed"}`);
      await onUpdated();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
      await loadPosts();
      await onUpdated();
    } finally {
      setBusy(false);
    }
  };

  const filteredPosts =
    filter === "all" ? posts : posts.filter((p) => p.status === filter);

  return (
    <div className="space-y-5">
      <div className="border-b border-zinc-800/80 pb-4">
        <h1 className="text-xl font-semibold tracking-tight text-zinc-100">
          LinkedIn Post Manager
        </h1>
        <p className="mt-0.5 text-xs text-zinc-400">
          Write manually or generate with qwen3.5:4b, attach images or PDFs, publish now, schedule for later, or retry failed posts.
        </p>
      </div>

      {/* AI Generator Bar */}
      <form
        onSubmit={(e) => void handleGenerateAi(e)}
        className="rounded-lg border border-zinc-800 bg-[#121215] p-4 space-y-2.5"
      >
        <div className="grid gap-3 md:grid-cols-4">
          <input
            required
            value={aiTopic}
            onChange={(e) => setAiTopic(e.target.value)}
            placeholder="AI Post Topic (e.g. FastAPI + Electron security)"
            className={`md:col-span-2 ${inputCls}`}
          />
          <select
            value={aiFormat}
            onChange={(e) => setAiFormat(e.target.value)}
            className={inputCls}
          >
            <option value="technical">Technical Deep Dive</option>
            <option value="project_launch">Project Launch</option>
            <option value="case_study">Case Study</option>
            <option value="learning">Learning Reflection</option>
            <option value="career_update">Career Update</option>
            <option value="educational">Educational</option>
            <option value="storytelling">Storytelling</option>
          </select>
          <button
            type="submit"
            disabled={busy}
            className="inline-flex items-center justify-center gap-1.5 rounded-md bg-zinc-100 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-white disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" />
            {busy ? "Generating..." : "Generate AI Post"}
          </button>
        </div>
        <input
          value={aiNotes}
          onChange={(e) => setAiNotes(e.target.value)}
          placeholder="Optional key points or constraints for AI (never invented)..."
          className={inputCls}
        />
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
        {/* Left: Post History List */}
        <div className="min-w-0 rounded-lg border border-zinc-800 bg-[#121215] p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
              Posts &amp; Queue
            </h2>
            <button
              type="button"
              onClick={() => {
                setSelected(null);
                setConfirmOpen(false);
                setTitle("");
                setBody("");
              }}
              className="text-xs font-medium text-zinc-200 underline-offset-2 hover:underline"
            >
              + New Manual
            </button>
          </div>

          <div className="flex flex-wrap gap-1 text-[11px]">
            {["all", "draft", "scheduled", "published", "failed"].map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => setFilter(st)}
                className={`rounded px-2 py-1 capitalize transition ${
                  filter === st
                    ? "bg-zinc-800 text-zinc-100 font-medium"
                    : "bg-[#0c0c0e] text-zinc-400 hover:text-zinc-200"
                }`}
              >
                {st}
              </button>
            ))}
          </div>

          <div className="max-h-[480px] space-y-1.5 overflow-y-auto pr-1">
            {filteredPosts.length === 0 ? (
              <p className="py-6 text-center text-xs text-zinc-500">No posts in this view.</p>
            ) : (
              filteredPosts.map((p) => (
                <div
                  key={p.id}
                  onClick={() => selectPost(p)}
                  className={`cursor-pointer rounded-md border p-2.5 transition ${
                    selected?.id === p.id
                      ? "border-zinc-600 bg-zinc-800/80"
                      : "border-zinc-800/80 bg-[#0e0e11] hover:border-zinc-700"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-xs font-medium text-zinc-100">
                      {p.title || "Post"}
                    </span>
                    <StatusPill value={p.status} />
                  </div>
                  <p className="mt-1 line-clamp-2 text-[11px] text-zinc-500">{p.commentary}</p>
                  {p.error_message && (
                    <div className="mt-1.5 flex items-center justify-between gap-2 text-[11px] text-rose-300">
                      <span className="truncate">{p.error_message}</span>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          void handleRetry(p);
                        }}
                        className="inline-flex shrink-0 items-center gap-1 rounded bg-rose-500/20 px-2 py-0.5 font-medium text-rose-200 hover:bg-rose-500/30"
                      >
                        <RotateCcw className="h-3 w-3" />
                        Retry
                      </button>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </div>

        {/* Right: Editor + Live LinkedIn Preview */}
        <div className="min-w-0 space-y-4 lg:col-span-2">
          <div className="rounded-lg border border-zinc-800 bg-[#121215] p-4 space-y-3.5">
            <div className="flex items-center justify-between border-b border-zinc-800/80 pb-2.5">
              <h2 className="text-sm font-semibold text-zinc-100">
                {selected ? "Edit & Publish Post" : "Write New Manual Post"}
              </h2>
              {selected && <StatusPill value={confirmOpen ? "awaiting_confirmation" : selected.status} />}
            </div>

            <input
              value={title}
              disabled={selected?.status === "published"}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Internal title / media label"
              className={inputCls}
            />

            <textarea
              rows={9}
              value={body}
              disabled={selected?.status === "published"}
              onChange={(e) => setBody(e.target.value)}
              placeholder="Write your LinkedIn post commentary..."
              className="w-full rounded-md border border-zinc-800 bg-[#0c0c0e] p-3 text-xs leading-relaxed text-zinc-100 placeholder:text-zinc-600 outline-none focus:border-zinc-500"
            />

            <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-zinc-400">
              <span className="font-mono text-[11px]">{body.length} / 3000 characters</span>
              {selected?.media_filename ? (
                <div className="flex min-w-0 items-center gap-2 rounded-md border border-zinc-700 bg-[#0c0c0e] px-2.5 py-1 text-zinc-200">
                  <Paperclip className="h-3.5 w-3.5 shrink-0 text-zinc-400" />
                  <span className="truncate text-[11px]">
                    {selected.media_filename} ({selected.media_kind})
                  </span>
                  {selected.status !== "published" && (
                    <button
                      type="button"
                      onClick={() => void handleRemoveMedia()}
                      className="text-rose-400 hover:text-rose-300"
                      aria-label="Remove attached media"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              ) : (
                selected &&
                selected.status !== "published" && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleAttachMedia()}
                    className="inline-flex items-center gap-1.5 rounded-md border border-zinc-700 bg-[#141418] px-3 py-1.5 text-xs text-zinc-200 hover:bg-zinc-800"
                  >
                    <Paperclip className="h-3.5 w-3.5" />
                    Attach Image / PDF
                  </button>
                )
              )}
            </div>

            {!selected ? (
              <div className="flex justify-end">
                <button
                  type="button"
                  disabled={busy || !body.trim()}
                  onClick={(e) => void handleCreateManual(e)}
                  className="rounded-md bg-zinc-100 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-white disabled:opacity-50"
                >
                  Save Draft
                </button>
              </div>
            ) : selected.status !== "published" ? (
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-zinc-800 pt-3.5">
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="datetime-local"
                    value={scheduleInput}
                    onChange={(e) => setScheduleInput(e.target.value)}
                    className="rounded-md border border-zinc-800 bg-[#0c0c0e] px-2.5 py-1.5 text-xs text-zinc-200"
                  />
                  <button
                    type="button"
                    disabled={busy || !scheduleInput}
                    onClick={() => void handleSchedule()}
                    className="inline-flex items-center gap-1.5 rounded-md border border-zinc-700 bg-[#141418] px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800 disabled:opacity-50"
                  >
                    <Clock className="h-3.5 w-3.5" />
                    Schedule
                  </button>
                  {selected.status === "scheduled" && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleCancelSchedule(selected.id)}
                      className="rounded-md border border-zinc-700 px-3 py-1.5 text-xs text-zinc-300 hover:bg-zinc-800"
                    >
                      Cancel Schedule
                    </button>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDiscard()}
                    className="inline-flex items-center gap-1.5 rounded-md border border-zinc-800 bg-[#0e0e11] px-3 py-1.5 text-xs text-zinc-400 hover:border-rose-500/40 hover:text-rose-200 disabled:opacity-50"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Discard Draft
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleSaveEdit()}
                    className="rounded-md border border-zinc-700 bg-[#141418] px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800"
                  >
                    Save Draft
                  </button>
                  {selected.status === "failed" ? (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleRetry(selected)}
                      className="inline-flex items-center gap-1.5 rounded-md bg-amber-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-amber-500"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      {selected.ambiguous_outcome ? "Verify & Retry Publish" : "Retry Publish"}
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={busy || !body.trim()}
                      onClick={() => void handlePreparePublishDialog()}
                      className="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                    >
                      <Send className="h-3.5 w-3.5" />
                      Publish Now
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">
                Confirmed by LinkedIn &middot; URN:{" "}
                <span className="font-mono break-all">{selected.linkedin_post_urn}</span>
              </div>
            )}
          </div>

          {/* Preview Box */}
          <div className="rounded-lg border border-zinc-800 bg-[#121215] p-4">
            <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
              LinkedIn Feed Preview
            </div>
            <div className="whitespace-pre-wrap break-words rounded-md border border-zinc-800 bg-[#0c0c0e] p-3.5 text-xs leading-relaxed text-zinc-200">
              {body.trim() || "Your post preview will appear here..."}
            </div>
          </div>
        </div>
      </div>
      <ConfirmPublishModal
        open={confirmOpen}
        title="Confirm LinkedIn Post Publication"
        content={formattedPreview}
        attachmentLabel={selected?.media_filename ? `${selected.media_filename} (${selected.media_kind})` : null}
        busy={busy}
        confirmLabel="Confirm & Publish"
        onConfirm={() => void handlePublish()}
        onCancel={() => setConfirmOpen(false)}
      />
    </div>
  );
};
