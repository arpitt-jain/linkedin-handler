import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Download,
  HardDrive,
  Loader2,
  Pause,
  Play,
  RefreshCw,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import { desktopClient } from "../lib/api";
import type { AISetupOverview, CatalogModel, ModelDownloadStatus } from "../types/desktop";
import { StatusPill } from "./StatusPill";

interface StandaloneModelPanelProps {
  mode?: "onboarding" | "settings";
  onReady?: () => Promise<void> | void;
}

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return "0 MB";
  const gb = bytes / (1024 * 1024 * 1024);
  if (gb >= 1) return `${gb.toFixed(2)} GB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatSpeed(bps: number): string {
  if (!bps || bps <= 0) return "0 MB/s";
  return `${(bps / (1024 * 1024)).toFixed(2)} MB/s`;
}

const PHASE_LABELS: Record<ModelDownloadStatus["phase"], string> = {
  idle: "Idle",
  downloading: "Downloading GGUF Model",
  paused: "Download Paused (Resumable)",
  verifying: "Verifying SHA256 Checksum",
  starting_runtime: "Starting Embedded llama.cpp Server",
  testing_inference: "Running Live Test Inference",
  ready: "AI Ready",
  error: "Download / Startup Error",
};

export const StandaloneModelPanel: React.FC<StandaloneModelPanelProps> = ({
  mode = "settings",
  onReady,
}) => {
  const [overview, setOverview] = useState<AISetupOverview | null>(null);
  const [selectedId, setSelectedId] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const pollRef = useRef<number | null>(null);
  const mountedRef = useRef(true);

  const stopPolling = () => {
    if (pollRef.current !== null) {
      window.clearInterval(pollRef.current);
      pollRef.current = null;
    }
  };

  const loadOverview = useCallback(async () => {
    try {
      const data = await desktopClient.getAiSetupOverview();
      if (!mountedRef.current) return null;
      setOverview(data);
      setSelectedId((prev) => prev || data.hardware.recommended_model_id);
      return data;
    } catch (e) {
      if (mountedRef.current) {
        setErr(e instanceof Error ? e.message : String(e));
      }
      return null;
    }
  }, []);

  const ensurePollActive = useCallback(() => {
    if (pollRef.current !== null) return;
    pollRef.current = window.setInterval(async () => {
      try {
        const dl = await desktopClient.getModelDownloadStatus();
        if (!mountedRef.current) return;
        setOverview((prev) => (prev ? { ...prev, download: dl } : prev));
        if (dl.phase === "ready" || dl.phase === "error" || dl.phase === "paused" || dl.phase === "idle") {
          stopPolling();
          const refreshed = await loadOverview();
          if (dl.phase === "ready" && refreshed?.runtime.available) {
            setMsg("Model verified with SHA256, llama.cpp server started, and test inference succeeded.");
            if (onReady) await onReady();
          }
          if (dl.phase === "error" && dl.error_message) {
            setErr(dl.error_message);
          }
        }
      } catch {
        stopPolling();
      }
    }, 500);
  }, [loadOverview, onReady]);

  useEffect(() => {
    mountedRef.current = true;
    void (async () => {
      const data = await loadOverview();
      if (
        data &&
        ["downloading", "verifying", "starting_runtime", "testing_inference"].includes(
          data.download.phase
        )
      ) {
        ensurePollActive();
      }
    })();
    return () => {
      mountedRef.current = false;
      stopPolling();
    };
  }, [ensurePollActive, loadOverview]);

  const handleStartOrResume = async (modelId: string) => {
    setErr(null);
    setMsg(null);
    setBusy(true);
    try {
      const dl = await desktopClient.startModelDownload(modelId);
      setOverview((prev) => (prev ? { ...prev, download: dl } : prev));
      ensurePollActive();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handlePause = async () => {
    try {
      const dl = await desktopClient.pauseModelDownload();
      stopPolling();
      setOverview((prev) => (prev ? { ...prev, download: dl } : prev));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  };

  const handleCancel = async () => {
    try {
      const dl = await desktopClient.cancelModelDownload();
      stopPolling();
      setOverview((prev) => (prev ? { ...prev, download: dl } : prev));
      await loadOverview();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  };

  const handleActivate = async (modelId: string) => {
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      const rt = await desktopClient.activateModel(modelId);
      await loadOverview();
      setMsg(rt.reason);
      if (onReady && rt.available) await onReady();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleVerify = async (modelId: string) => {
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      const res = await desktopClient.verifyModelIntegrity(modelId, true);
      await loadOverview();
      if (res.verified) {
        setMsg(`SHA256 verified cleanly for ${modelId}.`);
      } else {
        setErr(res.note);
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (model: CatalogModel) => {
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      await desktopClient.deleteModel(model.model_id);
      await loadOverview();
      setMsg(`Deleted ${model.display_name} from local storage.`);
      if (onReady) await onReady();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleTestInference = async () => {
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      const res = await desktopClient.runTestInference();
      await loadOverview();
      const bench = res.benchmark as { latency_ms?: number; tokens_per_sec?: number; gpu_mode?: string };
      setMsg(
        `Local inference passed (${bench.latency_ms ?? "?"} ms, ${bench.tokens_per_sec ?? "?"} tok/s, mode: ${bench.gpu_mode ?? "auto"}).`
      );
      if (onReady) await onReady();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  if (!overview) {
    return (
      <div className="rounded-md border border-zinc-800 bg-[#0d0d10] p-4 text-xs text-zinc-400">
        Inspecting hardware and local AI runtime...
      </div>
    );
  }

  const { hardware, models, runtime, download } = overview;
  const activePhase = download.phase;
  const isDownloading = ["downloading", "verifying", "starting_runtime", "testing_inference"].includes(
    activePhase
  );
  const selectedModel = models.find((m) => m.model_id === selectedId) || models[0];
  const needsRecovery = runtime.state === "model_missing" || runtime.state === "model_corrupted";

  return (
    <div className="space-y-4">
      {/* Hardware & Runtime Header */}
      <div className="grid gap-3 md:grid-cols-2">
        <div className="rounded-md border border-zinc-800 bg-[#0d0d10] p-3.5 space-y-2 text-xs">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 font-semibold text-zinc-200">
              <Cpu className="h-3.5 w-3.5 text-zinc-400" />
              Detected Hardware
            </span>
            <span className="font-mono text-[11px] text-zinc-500">{hardware.cpu_cores} threads</span>
          </div>
          <div className="space-y-1 text-[11px] text-zinc-400">
            <div>
              RAM: <span className="font-mono text-zinc-200">{hardware.total_ram_gb} GB</span> total (
              {hardware.available_ram_gb} GB free) &middot; Disk:{" "}
              <span className="font-mono text-zinc-200">{hardware.disk_free_gb} GB</span> free
            </div>
            <div className="truncate">
              Accelerator:{" "}
              <span className="text-zinc-200">
                {hardware.gpu_name
                  ? `${hardware.gpu_name} (${hardware.gpu_vram_gb} GB VRAM)`
                  : "CPU Inference Mode"}
              </span>
            </div>
          </div>
        </div>

        <div className="rounded-md border border-zinc-800 bg-[#0d0d10] p-3.5 space-y-2 text-xs">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 font-semibold text-zinc-200">
              <HardDrive className="h-3.5 w-3.5 text-zinc-400" />
              Standalone Runtime (llama.cpp)
            </span>
            <StatusPill
              value={runtime.available ? "connected" : "warning"}
              label={runtime.available ? "AI Ready" : runtime.state === "model_corrupted" ? "Corrupted" : "Setup Required"}
            />
          </div>
          <p className="text-[11px] text-zinc-400 break-words">{runtime.reason}</p>
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-zinc-500">
            <span className="truncate font-mono" title={hardware.models_dir}>
              Models: {hardware.models_dir}
            </span>
            {runtime.available && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleTestInference()}
                className="inline-flex items-center gap-1 rounded border border-zinc-700 bg-zinc-900 px-2 py-0.5 text-[11px] text-zinc-200 hover:bg-zinc-800"
              >
                <RefreshCw className="h-3 w-3" />
                Test Inference
              </button>
            )}
          </div>
        </div>
      </div>

      {needsRecovery && !isDownloading && (
        <div className="flex items-start gap-2.5 rounded-md border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <div className="font-semibold">
              {runtime.state === "model_corrupted"
                ? "Model Integrity Check Failed — Recovery Ready"
                : "No Local GGUF Model Installed"}
            </div>
            <p className="mt-0.5 text-[11px] text-amber-200/80">
              External Ollama is not required. Select a verified Qwen model below and download it once to enable 100% offline inference.
            </p>
          </div>
        </div>
      )}

      {/* Active Download / Verification / Inference Test Progress */}
      {(isDownloading || activePhase === "paused" || activePhase === "error") && (
        <div className="rounded-md border border-zinc-700 bg-[#0d0d10] p-3.5 space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-medium text-zinc-100">
              {isDownloading && <Loader2 className="h-3.5 w-3.5 animate-spin text-zinc-200" />}
              <span>{PHASE_LABELS[activePhase]}</span>
            </div>
            <div className="font-mono text-[11px] text-zinc-400">
              {download.percent.toFixed(1)}% &middot; {formatBytes(download.downloaded_bytes)} /{" "}
              {formatBytes(download.total_bytes)}
              {activePhase === "downloading" &&
                ` · ${formatSpeed(download.speed_bps)}${
                  download.eta_seconds ? ` · ETA ${Math.ceil(download.eta_seconds)}s` : ""
                }`}
            </div>
          </div>

          <div className="h-1.5 w-full overflow-hidden rounded-full bg-zinc-900 border border-zinc-800">
            <div
              className={`h-full transition-all duration-300 ${
                activePhase === "error" ? "bg-rose-500" : "bg-zinc-200"
              }`}
              style={{ width: `${Math.max(2, Math.min(100, download.percent))}%` }}
            />
          </div>

          {download.error_message && (
            <div className="text-[11px] text-rose-300">{download.error_message}</div>
          )}

          <div className="flex flex-wrap justify-end gap-2">
            {activePhase === "downloading" && (
              <button
                type="button"
                onClick={() => void handlePause()}
                className="inline-flex items-center gap-1 rounded border border-zinc-700 px-2.5 py-1 text-[11px] text-zinc-200 hover:bg-zinc-800"
              >
                <Pause className="h-3 w-3" />
                Pause
              </button>
            )}
            {(activePhase === "paused" || activePhase === "error") && download.model_id && (
              <button
                type="button"
                onClick={() => void handleStartOrResume(download.model_id!)}
                className="inline-flex items-center gap-1 rounded bg-zinc-100 px-2.5 py-1 text-[11px] font-semibold text-zinc-950 hover:bg-white"
              >
                <Play className="h-3 w-3" />
                Resume Download
              </button>
            )}
            <button
              type="button"
              onClick={() => void handleCancel()}
              className="inline-flex items-center gap-1 rounded border border-zinc-800 px-2.5 py-1 text-[11px] text-zinc-400 hover:text-zinc-200"
            >
              <X className="h-3 w-3" />
              Cancel
            </button>
          </div>
        </div>
      )}

      {msg && (
        <div className="flex items-center gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
          <span>{msg}</span>
        </div>
      )}
      {err && (
        <div className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
          {err}
        </div>
      )}

      {/* Catalog List */}
      <div className="space-y-2">
        {models.map((m) => {
          const isRecommended = m.model_id === hardware.recommended_model_id;
          const isActive =
            runtime.available &&
            (runtime.model_id === m.display_name ||
              runtime.installed_models.includes(m.model_id));
          const isSelected = selectedModel?.model_id === m.model_id;
          const hasPartial = m.partial_bytes > 0 && !m.installed;

          return (
            <div
              key={m.model_id}
              onClick={() => setSelectedId(m.model_id)}
              className={`cursor-pointer rounded-md border p-3 transition ${
                isSelected
                  ? "border-zinc-600 bg-zinc-900/80"
                  : "border-zinc-800/80 bg-[#0d0d10] hover:border-zinc-700"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <span className="text-xs font-semibold text-zinc-100">{m.display_name}</span>
                  <span className="font-mono text-[11px] text-zinc-400">
                    {formatBytes(m.size_bytes)}
                  </span>
                  {isRecommended && (
                    <span className="rounded border border-blue-500/30 bg-blue-500/10 px-1.5 py-0.5 text-[10px] font-medium text-blue-300">
                      Recommended
                    </span>
                  )}
                  {m.verified && (
                    <span className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] text-emerald-300">
                      <ShieldCheck className="h-3 w-3" />
                      SHA256 Verified
                    </span>
                  )}
                  {hasPartial && (
                    <span className="rounded border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 text-[10px] text-amber-300">
                      Resumable ({formatBytes(m.partial_bytes)})
                    </span>
                  )}
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-1.5">
                  {m.verified ? (
                    <>
                      {!isActive && (
                        <button
                          type="button"
                          disabled={busy || isDownloading}
                          onClick={(e) => {
                            e.stopPropagation();
                            void handleActivate(m.model_id);
                          }}
                          className="rounded bg-zinc-100 px-2.5 py-1 text-[11px] font-semibold text-zinc-950 hover:bg-white disabled:opacity-50"
                        >
                          Use Model
                        </button>
                      )}
                      {isActive && <StatusPill value="connected" label="Active" />}
                      {mode === "settings" && (
                        <>
                          <button
                            type="button"
                            disabled={busy || isDownloading}
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleVerify(m.model_id);
                            }}
                            className="rounded border border-zinc-700 px-2 py-1 text-[11px] text-zinc-300 hover:bg-zinc-800"
                          >
                            Verify
                          </button>
                          <button
                            type="button"
                            disabled={busy || isDownloading}
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleDelete(m);
                            }}
                            className="inline-flex items-center gap-1 rounded border border-rose-500/30 px-2 py-1 text-[11px] text-rose-300 hover:bg-rose-500/10"
                          >
                            <Trash2 className="h-3 w-3" />
                            Delete
                          </button>
                        </>
                      )}
                    </>
                  ) : (
                    <button
                      type="button"
                      disabled={busy || isDownloading}
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleStartOrResume(m.model_id);
                      }}
                      className="inline-flex items-center gap-1.5 rounded bg-zinc-100 px-3 py-1 text-[11px] font-semibold text-zinc-950 hover:bg-white disabled:opacity-50"
                    >
                      <Download className="h-3 w-3" />
                      {hasPartial ? "Resume & Activate" : "Download & Activate"}
                    </button>
                  )}
                </div>
              </div>
              <p className="mt-1 text-[11px] text-zinc-400">{m.description}</p>
              <div className="mt-1 font-mono text-[10px] text-zinc-500 truncate">
                SHA256: {m.sha256}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
