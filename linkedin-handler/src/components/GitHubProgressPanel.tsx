import React from "react";
import { AlertCircle, CheckCircle2, Circle, Loader2, RotateCcw } from "lucide-react";
import type { GitHubAnalyzeJobStatus } from "../types/desktop";
import { StatusPill } from "./StatusPill";

export const ANALYSIS_STAGE_ORDER = [
  { key: "fetching_repository", label: "Fetching Repository" },
  { key: "reading_readme", label: "Reading README" },
  { key: "inspecting_technologies", label: "Inspecting Technologies" },
  { key: "analyzing_project", label: "Analysing Project" },
  { key: "generating_post", label: "Generating LinkedIn Post" },
  { key: "preparing_draft", label: "Preparing Draft" },
] as const;

interface GitHubProgressPanelProps {
  job: GitHubAnalyzeJobStatus | null;
  elapsedSeconds: number;
  onRetry?: () => void;
}

export const GitHubProgressPanel: React.FC<GitHubProgressPanelProps> = ({
  job,
  elapsedSeconds,
  onRetry,
}) => {
  if (!job) return null;

  const isRunning = job.status === "running";
  const isCompleted = job.status === "completed";
  const isFailed = job.status === "failed";
  const activeStep = job.step_index || 1;

  const pillValue = isRunning ? "analyzing" : isCompleted ? "draft_ready" : "failed";

  return (
    <div
      className={`rounded-lg border p-4 space-y-3.5 ${
        isFailed
          ? "border-rose-500/35 bg-[#121215]"
          : isCompleted
          ? "border-emerald-500/30 bg-[#121215]"
          : "border-zinc-800 bg-[#121215]"
      }`}
      aria-live="polite"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2.5">
          {isRunning ? (
            <Loader2 className="h-4 w-4 shrink-0 animate-spin text-zinc-200" />
          ) : isCompleted ? (
            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
          ) : (
            <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
          )}
          <span className="truncate text-xs font-semibold text-zinc-100">{job.stage_label}</span>
          <StatusPill value={pillValue} />
        </div>

        <div className="flex items-center gap-3">
          <span className="font-mono text-[11px] text-zinc-400">
            Stage {Math.min(activeStep, job.total_steps)}/{job.total_steps} &middot;{" "}
            {elapsedSeconds.toFixed(1)}s
          </span>
          {isFailed && onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="inline-flex items-center gap-1.5 rounded-md bg-rose-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-rose-500"
            >
              <RotateCcw className="h-3 w-3" />
              Retry Analysis
            </button>
          )}
        </div>
      </div>

      {/* Indeterminate bar while running; clean terminal line when stopped */}
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#0c0c0e] border border-zinc-800/80">
        {isRunning ? (
          <div className="animate-indeterminate-bar h-full w-1/3 rounded-full bg-zinc-200" />
        ) : isCompleted ? (
          <div className="h-full w-full rounded-full bg-emerald-500/80" />
        ) : (
          <div className="h-full w-full rounded-full bg-rose-500/70" />
        )}
      </div>

      <p className={`text-xs break-words ${isFailed ? "text-rose-300" : "text-zinc-400"}`}>
        {isFailed ? job.error_message || job.description : job.description}
      </p>

      {/* Real backend execution stages */}
      <div className="grid gap-1.5 sm:grid-cols-3 lg:grid-cols-6">
        {ANALYSIS_STAGE_ORDER.map((stage, idx) => {
          const stepNumber = idx + 1;
          const stepDone = isCompleted || (isRunning && stepNumber < activeStep);
          const stepCurrent = isRunning && stepNumber === activeStep;
          const stepFailed = isFailed && stepNumber === activeStep;

          return (
            <div
              key={stage.key}
              className={`flex items-center gap-1.5 rounded border px-2 py-1.5 text-[11px] ${
                stepFailed
                  ? "border-rose-500/35 bg-rose-500/10 text-rose-200"
                  : stepCurrent
                  ? "border-zinc-500 bg-zinc-800/90 text-zinc-100 font-medium"
                  : stepDone
                  ? "border-emerald-500/25 bg-emerald-500/5 text-emerald-300"
                  : "border-zinc-800/70 bg-[#0e0e11] text-zinc-500"
              }`}
            >
              {stepDone ? (
                <CheckCircle2 className="h-3 w-3 shrink-0 text-emerald-400" />
              ) : stepFailed ? (
                <AlertCircle className="h-3 w-3 shrink-0 text-rose-400" />
              ) : stepCurrent ? (
                <Loader2 className="h-3 w-3 shrink-0 animate-spin text-zinc-200" />
              ) : (
                <Circle className="h-3 w-3 shrink-0 text-zinc-600" />
              )}
              <span className="truncate">{stage.label}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
};
