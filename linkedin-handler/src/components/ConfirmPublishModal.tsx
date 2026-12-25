import React from "react";
import { AlertTriangle, Send, X } from "lucide-react";
import { StatusPill } from "./StatusPill";

interface ConfirmPublishModalProps {
  open: boolean;
  title: string;
  content: string;
  subtitle?: string;
  attachmentLabel?: string | null;
  confirmLabel?: string;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export const ConfirmPublishModal: React.FC<ConfirmPublishModalProps> = ({
  open,
  title,
  content,
  subtitle,
  attachmentLabel,
  confirmLabel = "Confirm & Publish",
  busy = false,
  onConfirm,
  onCancel,
}) => {
  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4"
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div className="w-full max-w-2xl rounded-lg border border-zinc-800 bg-[#121215] shadow-2xl">
        <div className="flex items-center justify-between border-b border-zinc-800 px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <h2 className="text-sm font-semibold text-zinc-100">{title}</h2>
            <StatusPill value={busy ? "publishing" : "awaiting_confirmation"} />
          </div>
          <button
            type="button"
            disabled={busy}
            aria-label="Close confirmation dialog"
            onClick={onCancel}
            className="rounded p-1 text-zinc-400 hover:bg-zinc-800 hover:text-zinc-200 disabled:opacity-50"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-3.5 p-5">
          {subtitle && <p className="text-xs text-zinc-400">{subtitle}</p>}

          <div className="flex items-start gap-2.5 rounded-md border border-amber-500/30 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-200">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
            <span>
              Review the exact LinkedIn-formatted text below. Clicking{" "}
              <strong>{confirmLabel}</strong> sends this content publicly via the official LinkedIn API.
            </span>
          </div>

          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
              <span>Exact Text to Publish</span>
              <span className="font-mono text-zinc-500">{content.length} chars</span>
            </div>
            <div className="max-h-72 overflow-y-auto whitespace-pre-wrap break-words rounded-md border border-zinc-800 bg-[#0c0c0e] p-3.5 text-xs leading-relaxed text-zinc-100">
              {content}
            </div>
          </div>

          {attachmentLabel && (
            <div className="rounded-md border border-zinc-800 bg-[#0e0e11] px-3 py-2 font-mono text-[11px] text-zinc-300">
              Attachment: {attachmentLabel}
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-2.5 border-t border-zinc-800 px-5 py-3.5">
          <button
            type="button"
            disabled={busy}
            onClick={onCancel}
            className="rounded-md border border-zinc-700 bg-[#141418] px-3.5 py-2 text-xs font-medium text-zinc-200 hover:bg-zinc-800 disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={busy || !content.trim()}
            onClick={onConfirm}
            className="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" />
            {busy ? "Publishing..." : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
};
