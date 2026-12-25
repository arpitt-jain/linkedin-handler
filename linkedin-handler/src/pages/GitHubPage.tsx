import React, { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  FolderGit2,
  RefreshCw,
  RotateCcw,
  Save,
  Send,
  Sparkles,
  Trash2,
} from "lucide-react";
import { ConfirmPublishModal } from "../components/ConfirmPublishModal";
import { GitHubProgressPanel } from "../components/GitHubProgressPanel";
import { StatusPill } from "../components/StatusPill";
import { desktopClient, isOutputLimitError } from "../lib/api";
import type {
  GitHubAnalyzeJobStatus,
  GitHubAnalyzeResponse,
  GitHubProjectRecord,
  PostRecord,
} from "../types/desktop";

interface GitHubPageProps {
  onUpdated: () => Promise<void>;
}

const inputCls =
  "w-full rounded-md border border-zinc-800 bg-[#0c0c0e] px-3 py-2 text-xs text-zinc-100 placeholder:text-zinc-600 outline-none focus:border-zinc-500";

export const GitHubPage: React.FC<GitHubPageProps> = ({ onUpdated }) => {
  const [repoUrl, setRepoUrl] = useState("");
  const [userNotes, setUserNotes] = useState("");
  const [forceRegen, setForceRegen] = useState(false);
  const [projects, setProjects] = useState<GitHubProjectRecord[]>([]);
  const [selected, setSelected] = useState<GitHubProjectRecord | null>(null);
  const [linkedPost, setLinkedPost] = useState<PostRecord | null>(null);
  const [draftBody, setDraftBody] = useState("");
  const [busy, setBusy] = useState(false);

  // Real-time progress tracking state
  const [jobStatus, setJobStatus] = useState<GitHubAnalyzeJobStatus | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const mountedRef = useRef(true);
  const timerRef = useRef<number | null>(null);

  // Explicit two-step confirmation dialog
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [formattedPreview, setFormattedPreview] = useState("");

  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const stopElapsedTimer = () => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
  };

  const loadProjects = async () => {
    const list = await desktopClient.listGitHubProjects();
    if (mountedRef.current) {
      setProjects(list);
    }
    return list;
  };

  useEffect(() => {
    mountedRef.current = true;
    void loadProjects();
    return () => {
      mountedRef.current = false;
      stopElapsedTimer();
    };
  }, []);

  const selectProject = async (proj: GitHubProjectRecord) => {
    setSelected(proj);
    setConfirmOpen(false);
    if (proj.post_id) {
      const posts = await desktopClient.listPosts();
      const found = posts.find((p) => p.id === proj.post_id) || null;
      if (mountedRef.current) {
        setLinkedPost(found);
        setDraftBody(found?.commentary || "");
      }
    } else {
      setLinkedPost(null);
      setDraftBody("");
    }
  };

  const applyCompletedAnalysis = async (res: GitHubAnalyzeResponse) => {
    if (!mountedRef.current) return;
    setStatusMsg(res.message);
    await loadProjects();
    await selectProject(res.project);
    if (res.post) {
      setLinkedPost(res.post);
      setDraftBody(res.post.commentary);
    }
    await onUpdated();
  };

  const runAnalysis = async (targetUrl: string, notes: string, force: boolean) => {
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    setConfirmOpen(false);
    stopElapsedTimer();
    const startMs = Date.now();
    setElapsedSeconds(0);

    try {
      const started = await desktopClient.startGitHubAnalysis({
        repo_url: targetUrl.trim(),
        user_notes: notes.trim(),
        force_regenerate: force,
      });

      if (!mountedRef.current) return;
      setJobStatus({
        job_id: started.job_id,
        repo_url: targetUrl.trim(),
        status: "running",
        stage_key: started.stage_key,
        stage_label: started.stage_label,
        description: started.description,
        step_index: started.step_index,
        total_steps: started.total_steps,
        elapsed_seconds: 0,
        error_code: null,
        error_message: null,
        result: null,
      });

      timerRef.current = window.setInterval(() => {
        if (mountedRef.current) {
          setElapsedSeconds((Date.now() - startMs) / 1000);
        }
      }, 250);

      // Poll backend real execution stage until completed or failed
      while (mountedRef.current) {
        const snapshot = await desktopClient.getGitHubAnalysisStatus(started.job_id);
        if (!mountedRef.current) return;
        setJobStatus(snapshot);
        setElapsedSeconds(snapshot.elapsed_seconds || (Date.now() - startMs) / 1000);

        if (snapshot.status === "completed" && snapshot.result) {
          stopElapsedTimer();
          await applyCompletedAnalysis(snapshot.result);
          break;
        }
        if (snapshot.status === "failed") {
          stopElapsedTimer();
          const msg = snapshot.error_message || "Repository analysis failed.";
          if (snapshot.error_code === "ai_output_limit") {
            setErrorMsg(`${msg} You can retry analysis or shorten optional focus notes.`);
          } else {
            setErrorMsg(msg);
          }
          break;
        }
        await new Promise((resolve) => window.setTimeout(resolve, 350));
      }
    } catch (err) {
      stopElapsedTimer();
      if (!mountedRef.current) return;
      const rawMsg = err instanceof Error ? err.message : String(err);
      const friendlyMsg = isOutputLimitError(err)
        ? `${rawMsg} You can retry analysis or shorten optional focus notes.`
        : rawMsg;
      setErrorMsg(friendlyMsg);
      setJobStatus((prev) =>
        prev
          ? {
              ...prev,
              status: "failed",
              stage_key: "failed",
              stage_label: "Failed",
              error_message: friendlyMsg,
              description: friendlyMsg,
            }
          : null
      );
    } finally {
      stopElapsedTimer();
      if (mountedRef.current) {
        setBusy(false);
      }
    }
  };

  const handleAnalyze = async (e: React.FormEvent) => {
    e.preventDefault();
    await runAnalysis(repoUrl, userNotes, forceRegen);
  };

  const handleSaveDraft = async () => {
    if (!linkedPost) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const updated = await desktopClient.updatePost(linkedPost.id, {
        commentary: draftBody.trim(),
      });
      setLinkedPost(updated);
      setDraftBody(updated.commentary);
      setStatusMsg("Draft edits saved locally and formatted for LinkedIn.");
      await onUpdated();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleDiscardDraft = async () => {
    if (!linkedPost) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    setConfirmOpen(false);
    try {
      await desktopClient.discardPost(linkedPost.id);
      setLinkedPost(null);
      setDraftBody("");
      setStatusMsg("Draft discarded.");
      await loadProjects();
      await onUpdated();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handlePreparePublishDialog = async () => {
    if (!linkedPost || !draftBody.trim() || busy) return;
    setErrorMsg(null);
    try {
      const res = await desktopClient.formatPostPreview(draftBody.trim());
      setFormattedPreview(res.formatted_text);
      setDraftBody(res.formatted_text);
      setConfirmOpen(true);
    } catch (err) {
      setFormattedPreview(draftBody.trim());
      setConfirmOpen(true);
      setErrorMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const handleConfirmPublish = async () => {
    if (!linkedPost || busy) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const pub = await desktopClient.publishPost(linkedPost.id, formattedPreview || draftBody.trim());
      setLinkedPost(pub);
      setDraftBody(pub.commentary);
      setConfirmOpen(false);
      setStatusMsg(`Published project announcement. URN: ${pub.linkedin_post_urn || "confirmed"}`);
      await loadProjects();
      await onUpdated();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
      setConfirmOpen(false);
      await loadProjects();
      await onUpdated();
    } finally {
      setBusy(false);
    }
  };

  const handleRegenerateSelected = async () => {
    if (!selected) return;
    await runAnalysis(selected.repo_url, userNotes, true);
  };

  return (
    <div className="space-y-5">
      <div className="border-b border-zinc-800/80 pb-4">
        <h1 className="text-xl font-semibold tracking-tight text-zinc-100">
          GitHub Project-to-LinkedIn
        </h1>
        <p className="mt-0.5 text-xs text-zinc-400">
          Analyzes public repositories (or private repositories with a configured GitHub token) via GitHub REST API, Project Intelligence, and qwen3.5:4b. Always produces an editable draft for explicit confirmation.
        </p>
      </div>

      <form
        onSubmit={(e) => void handleAnalyze(e)}
        className="rounded-lg border border-zinc-800 bg-[#121215] p-4 space-y-3"
      >
        <div className="grid gap-3 md:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-medium text-zinc-300">
              GitHub Repository URL
            </label>
            <input
              required
              type="url"
              value={repoUrl}
              onChange={(e) => setRepoUrl(e.target.value)}
              placeholder="https://github.com/owner/repository"
              className={inputCls}
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-zinc-300">
              Optional Focus Notes
            </label>
            <input
              type="text"
              value={userNotes}
              onChange={(e) => setUserNotes(e.target.value)}
              placeholder="e.g., Emphasize local Ollama privacy and Electron architecture"
              className={inputCls}
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <label className="flex items-center gap-2 text-xs text-zinc-300 cursor-pointer">
            <input
              type="checkbox"
              checked={forceRegen}
              onChange={(e) => setForceRegen(e.target.checked)}
              className="rounded border-zinc-700 bg-[#0c0c0e] text-zinc-100"
            />
            Force regenerate even if this repository snapshot was analyzed before
          </label>
          <button
            type="submit"
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-md bg-zinc-100 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-white disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" />
            {busy ? "Analysing Repository..." : "Analyze & Draft Announcement"}
          </button>
        </div>
      </form>

      {/* Real-time analysis stage indicator */}
      <GitHubProgressPanel
        job={jobStatus}
        elapsedSeconds={elapsedSeconds}
        onRetry={
          repoUrl.trim() ? () => void runAnalysis(repoUrl, userNotes, forceRegen) : undefined
        }
      />

      {statusMsg && (
        <div className="flex items-center gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2.5 text-xs text-emerald-200">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span className="min-w-0 break-words">{statusMsg}</span>
        </div>
      )}
      {errorMsg && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200">
          <div className="flex min-w-0 items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span className="min-w-0 break-words">{errorMsg}</span>
          </div>
          {repoUrl.trim() && (
            <button
              type="button"
              disabled={busy}
              onClick={() => void runAnalysis(repoUrl, userNotes, forceRegen)}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-md bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-500 disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Retry Analysis
            </button>
          )}
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-3">
        <div className="min-w-0 rounded-lg border border-zinc-800 bg-[#121215] p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
              Analyzed Repositories
            </h2>
            <span className="font-mono text-[11px] text-zinc-500">{projects.length}</span>
          </div>
          {projects.length === 0 ? (
            <p className="py-6 text-center text-xs text-zinc-500">No repositories analyzed yet.</p>
          ) : (
            <div className="max-h-[560px] space-y-1.5 overflow-y-auto pr-1">
              {projects.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => void selectProject(p)}
                  className={`w-full rounded-md border p-2.5 text-left transition ${
                    selected?.id === p.id
                      ? "border-zinc-600 bg-zinc-800/80"
                      : "border-zinc-800/80 bg-[#0e0e11] hover:border-zinc-700"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="flex min-w-0 items-center gap-1.5 text-xs font-medium text-zinc-100">
                      <FolderGit2 className="h-3.5 w-3.5 shrink-0 text-zinc-400" />
                      <span className="truncate">{p.repo_full_name}</span>
                    </span>
                    <StatusPill value={p.status} />
                  </div>
                  <div className="mt-1 truncate text-[11px] text-zinc-500">{p.purpose}</div>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="min-w-0 space-y-4 lg:col-span-2">
          {selected ? (
            <>
              <div className="rounded-lg border border-zinc-800 bg-[#121215] p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800/80 pb-2.5">
                  <div className="min-w-0">
                    <h2 className="truncate text-sm font-semibold text-zinc-100">
                      {selected.repo_full_name}
                    </h2>
                    <div className="truncate font-mono text-[11px] text-zinc-500">
                      {selected.repo_url} &middot; branch: {selected.default_branch}
                    </div>
                  </div>
                  <StatusPill value={selected.status} />
                </div>

                <div className="space-y-2 text-xs text-zinc-300">
                  <p className="break-words">
                    <span className="font-semibold text-zinc-100">Purpose:</span> {selected.purpose}
                  </p>
                  <p className="break-words">
                    <span className="font-semibold text-zinc-100">Problem Solved:</span>{" "}
                    {selected.problem_solved}
                  </p>
                </div>

                {selected.technologies.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {selected.technologies.map((tech) => (
                      <span
                        key={tech}
                        className="rounded border border-zinc-700 bg-[#0c0c0e] px-2 py-0.5 font-mono text-[11px] text-zinc-300"
                      >
                        {tech}
                      </span>
                    ))}
                  </div>
                )}

                {selected.key_features.length > 0 && (
                  <div className="rounded-md border border-zinc-800 bg-[#0c0c0e] p-3">
                    <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                      Verified Features &amp; Technical Work
                    </div>
                    <ul className="list-disc space-y-1 pl-4 text-xs text-zinc-300">
                      {selected.key_features.map((feat, idx) => (
                        <li key={idx} className="break-words">{feat}</li>
                      ))}
                      {selected.technical_work.map((tw, idx) => (
                        <li key={`tw-${idx}`} className="break-words text-zinc-400">{tw}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {selected.releases.length > 0 && (
                  <div className="text-[11px] text-zinc-400">
                    <span className="font-semibold text-zinc-300">Releases:</span>{" "}
                    {selected.releases.join(", ")}
                  </div>
                )}

                {selected.evidence_items.length > 0 && (
                  <details className="rounded-md border border-zinc-800 bg-[#0c0c0e] p-3 text-xs">
                    <summary className="cursor-pointer font-medium text-zinc-400 hover:text-zinc-200">
                      Repository Evidence ({selected.evidence_items.length} grounded items)
                    </summary>
                    <div className="mt-2.5 space-y-2">
                      {selected.evidence_items.map((ev, idx) => (
                        <div
                          key={idx}
                          className="rounded border border-zinc-800/80 bg-[#121215] px-2.5 py-2 text-[11px]"
                        >
                          <div className="flex items-center justify-between gap-2 text-zinc-400">
                            <span className="font-semibold uppercase text-zinc-300">{ev.category}</span>
                            <span className="truncate font-mono text-zinc-500">
                              {ev.source_reference}
                            </span>
                          </div>
                          <p className="mt-1 break-words text-zinc-200">{ev.claim_text}</p>
                        </div>
                      ))}
                    </div>
                  </details>
                )}
              </div>

              {linkedPost ? (
                <div className="rounded-lg border border-zinc-800 bg-[#121215] p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-semibold text-zinc-100">
                      LinkedIn Project Announcement Draft
                    </h3>
                    <StatusPill
                      value={confirmOpen ? "awaiting_confirmation" : linkedPost.status}
                    />
                  </div>
                  <textarea
                    rows={10}
                    value={draftBody}
                    disabled={linkedPost.status === "published" || linkedPost.status === "publishing"}
                    onChange={(e) => setDraftBody(e.target.value)}
                    className="w-full rounded-md border border-zinc-800 bg-[#0c0c0e] p-3 text-xs leading-relaxed text-zinc-100 outline-none focus:border-zinc-500"
                  />
                  <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-zinc-400">
                    <span className="font-mono text-[11px]">
                      {linkedPost.linkedin_post_urn
                        ? `LinkedIn Post URN: ${linkedPost.linkedin_post_urn}`
                        : `${draftBody.length} / 3000 characters`}
                    </span>
                    {linkedPost.status !== "published" && (
                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleDiscardDraft()}
                          className="inline-flex items-center gap-1.5 rounded-md border border-zinc-800 bg-[#0e0e11] px-3 py-1.5 text-xs text-zinc-400 hover:border-rose-500/40 hover:text-rose-200 disabled:opacity-50"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          Discard Draft
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleRegenerateSelected()}
                          className="inline-flex items-center gap-1.5 rounded-md border border-zinc-700 bg-[#141418] px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800 disabled:opacity-50"
                        >
                          <RefreshCw className="h-3.5 w-3.5" />
                          Regenerate Draft
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleSaveDraft()}
                          className="inline-flex items-center gap-1.5 rounded-md border border-zinc-700 bg-[#141418] px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800 disabled:opacity-50"
                        >
                          <Save className="h-3.5 w-3.5" />
                          Save Draft
                        </button>
                        <button
                          type="button"
                          disabled={busy || !draftBody.trim()}
                          onClick={() => void handlePreparePublishDialog()}
                          className="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                        >
                          <Send className="h-3.5 w-3.5" />
                          Publish Announcement
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              ) : (
                <div className="rounded-lg border border-zinc-800 bg-[#121215] p-6 flex flex-wrap items-center justify-between gap-3 text-xs text-zinc-400">
                  <span>No active draft attached to this analyzed repository snapshot.</span>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleRegenerateSelected()}
                    className="inline-flex items-center gap-1.5 rounded-md border border-zinc-700 bg-[#141418] px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    Regenerate Draft
                  </button>
                </div>
              )}
            </>
          ) : (
            <div className="rounded-lg border border-zinc-800 bg-[#121215] p-10 text-center text-xs text-zinc-500">
              Paste a GitHub repository URL above to analyze and draft a grounded announcement.
            </div>
          )}
        </div>
      </div>

      <ConfirmPublishModal
        open={confirmOpen}
        title="Confirm GitHub Project Announcement"
        subtitle={selected ? `Repository: ${selected.repo_full_name}` : undefined}
        content={formattedPreview}
        busy={busy}
        confirmLabel="Confirm & Publish"
        onConfirm={() => void handleConfirmPublish()}
        onCancel={() => setConfirmOpen(false)}
      />
    </div>
  );
};
