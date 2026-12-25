import React, { useState } from "react";
import { Upload } from "lucide-react";

interface FileDropZoneProps {
  title: string;
  subtitle: string;
  busy?: boolean;
  onPickNative: () => Promise<void>;
  onDropFile: (file: File) => Promise<void>;
}

export const FileDropZone: React.FC<FileDropZoneProps> = ({
  title,
  subtitle,
  busy = false,
  onPickNative,
  onDropFile,
}) => {
  const [dragging, setDragging] = useState(false);

  const handleDrop = async (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setDragging(false);
    if (busy) return;
    const file = e.dataTransfer.files?.[0];
    if (file) {
      await onDropFile(file);
    }
  };

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      className={`flex flex-wrap items-center justify-between gap-4 rounded-lg border border-dashed px-4 py-4 transition-colors ${
        dragging
          ? "border-zinc-400 bg-zinc-900"
          : "border-zinc-800 bg-[#0e0e11] hover:border-zinc-700"
      }`}
    >
      <div className="flex min-w-0 items-center gap-3">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-zinc-800 bg-zinc-900 text-zinc-300">
          <Upload className="h-4 w-4" />
        </div>
        <div className="min-w-0">
          <div className="truncate text-xs font-medium text-zinc-200">{title}</div>
          <div className="truncate text-[11px] text-zinc-500">{subtitle}</div>
        </div>
      </div>
      <button
        type="button"
        disabled={busy}
        onClick={() => void onPickNative()}
        className="shrink-0 rounded-md bg-zinc-100 px-3 py-1.5 text-xs font-semibold text-zinc-950 transition-colors hover:bg-white disabled:opacity-50"
      >
        {busy ? "Processing..." : "Choose File"}
      </button>
    </div>
  );
};
