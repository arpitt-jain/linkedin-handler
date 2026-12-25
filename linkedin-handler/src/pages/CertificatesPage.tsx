import React, { useEffect, useState } from "react";
import { AlertCircle, Award, CheckCircle2, Eye, RefreshCw, Send, Trash2 } from "lucide-react";
import { ConfirmPublishModal } from "../components/ConfirmPublishModal";
import { FileDropZone } from "../components/FileDropZone";
import { StatusPill } from "../components/StatusPill";
import { desktopClient } from "../lib/api";
import type { CertificatePreview, CertificateRecord, PostRecord } from "../types/desktop";

interface CertificatesPageProps {
  onUpdated: () => Promise<void>;
}

const inputCls =
  "w-full rounded-md border border-zinc-800 bg-[#0c0c0e] px-3 py-2 text-xs text-zinc-100 placeholder:text-zinc-600 outline-none focus:border-zinc-500";

export const CertificatesPage: React.FC<CertificatesPageProps> = ({ onUpdated }) => {
  const [items, setItems] = useState<CertificateRecord[]>([]);
  const [selected, setSelected] = useState<CertificateRecord | null>(null);
  const [preview, setPreview] = useState<CertificatePreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [linkedPost, setLinkedPost] = useState<PostRecord | null>(null);
  const [attachFile, setAttachFile] = useState(true);
  const [busy, setBusy] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [formattedPreview, setFormattedPreview] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Editable verification fields
  const [title, setTitle] = useState("");
  const [issuer, setIssuer] = useState("");
  const [recipient, setRecipient] = useState("");
  const [issueDate, setIssueDate] = useState("");
  const [credId, setCredId] = useState("");
  const [skillsText, setSkillsText] = useState("");
  const [draftBody, setDraftBody] = useState("");

  const loadAll = async () => {
    const list = await desktopClient.listCertificates();
    setItems(list);
    return list;
  };

  useEffect(() => {
    void loadAll();
  }, []);

  const loadPreview = async (certId: string) => {
    setPreviewLoading(true);
    try {
      const data = await desktopClient.getCertificatePreview(certId);
      setPreview(data);
    } catch {
      setPreview(null);
    } finally {
      setPreviewLoading(false);
    }
  };

  const selectCert = async (cert: CertificateRecord) => {
    setSelected(cert);
    setConfirmOpen(false);
    setTitle(cert.certificate_title);
    setIssuer(cert.issuing_organization);
    setRecipient(cert.recipient_name);
    setIssueDate(cert.issue_date);
    setCredId(cert.credential_id);
    setSkillsText(cert.skills_topics.join(", "));
    void loadPreview(cert.id);

    if (cert.post_id) {
      const posts = await desktopClient.listPosts();
      const found = posts.find((p) => p.id === cert.post_id) || null;
      setLinkedPost(found);
      setDraftBody(found?.commentary || "");
    } else {
      setLinkedPost(null);
      setDraftBody("");
    }
  };

  const handleUploadResult = async (res: {
    certificate: CertificateRecord;
    post: PostRecord | null;
    message: string;
  }) => {
    setStatusMsg(res.message);
    await loadAll();
    await selectCert(res.certificate);
    if (res.post) {
      setLinkedPost(res.post);
      setDraftBody(res.post.commentary);
    }
    await onUpdated();
  };

  const handlePickNative = async () => {
    setErrorMsg(null);
    setStatusMsg(null);
    const picked = await desktopClient.pickFile("Select Certificate (PDF, JPG, PNG)", [
      { name: "Certificates", extensions: ["pdf", "jpg", "jpeg", "png"] },
    ]);
    if (!picked) return;
    setBusy(true);
    try {
      const res = await desktopClient.uploadCertificatePath(picked.filePath, attachFile);
      await handleUploadResult(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleDropFile = async (file: File) => {
    setErrorMsg(null);
    setStatusMsg(null);
    setBusy(true);
    try {
      const res = await desktopClient.uploadCertificateFile(file, attachFile);
      await handleUploadResult(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const runVerify = async () => {
    if (!selected) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    setConfirmOpen(false);
    try {
      const res = await desktopClient.verifyCertificate(selected.id, {
        certificate_title: title,
        issuing_organization: issuer,
        recipient_name: recipient,
        issue_date: issueDate,
        credential_id: credId,
        skills_topics: skillsText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        attach_certificate_file: attachFile,
        regenerate_post: true,
        auto_publish_if_enabled: false,
      });
      await handleUploadResult(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyAndGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    await runVerify();
  };

  const handleDiscardDraft = async () => {
    if (!linkedPost) return;
    setBusy(true);
    setErrorMsg(null);
    setConfirmOpen(false);
    try {
      await desktopClient.discardPost(linkedPost.id);
      setLinkedPost(null);
      setDraftBody("");
      setStatusMsg("Certificate post draft discarded.");
      await loadAll();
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

  const handlePublishDraft = async () => {
    if (!linkedPost || busy) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const published = await desktopClient.publishPost(linkedPost.id, formattedPreview || draftBody);
      setLinkedPost(published);
      setDraftBody(published.commentary);
      setConfirmOpen(false);
      setStatusMsg(`Published to LinkedIn. Post URN: ${published.linkedin_post_urn || "confirmed"}`);
      await loadAll();
      await onUpdated();
    } catch (err) {
      setConfirmOpen(false);
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="border-b border-zinc-800/80 pb-4">
        <h1 className="text-xl font-semibold tracking-tight text-zinc-100">
          Certificate-to-LinkedIn
        </h1>
        <p className="mt-0.5 text-xs text-zinc-400">
          Upload a PDF, JPG, or PNG certificate. Local OCR/PDF extraction and qwen3.5:4b verify metadata without inventing details.
        </p>
      </div>

      <div className="rounded-lg border border-zinc-800 bg-[#121215] p-4 space-y-3">
        <FileDropZone
          title="Drop a certificate here or browse via Native File Picker"
          subtitle="Supports PDF, JPG, and PNG (max 20 MB). Duplicate files are blocked via SHA-256."
          busy={busy}
          onPickNative={handlePickNative}
          onDropFile={handleDropFile}
        />
        <label className="flex items-center gap-2 text-xs text-zinc-300 cursor-pointer">
          <input
            type="checkbox"
            checked={attachFile}
            onChange={(e) => setAttachFile(e.target.checked)}
            className="rounded border-zinc-700 bg-[#0c0c0e] text-zinc-100"
          />
          Attach certificate image or PDF document when publishing to LinkedIn
        </label>
      </div>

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
        {/* Left: Processed certificates */}
        <div className="min-w-0 rounded-lg border border-zinc-800 bg-[#121215] p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
              Uploaded Certificates
            </h2>
            <span className="font-mono text-[11px] text-zinc-500">{items.length}</span>
          </div>
          {items.length === 0 ? (
            <p className="py-6 text-center text-xs text-zinc-500">No certificates uploaded yet.</p>
          ) : (
            <div className="max-h-[560px] space-y-1.5 overflow-y-auto pr-1">
              {items.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => void selectCert(c)}
                  className={`w-full rounded-md border p-2.5 text-left transition ${
                    selected?.id === c.id
                      ? "border-zinc-600 bg-zinc-800/80"
                      : "border-zinc-800/80 bg-[#0e0e11] hover:border-zinc-700"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="flex min-w-0 items-center gap-1.5 text-xs font-medium text-zinc-100">
                      <Award className="h-3.5 w-3.5 shrink-0 text-zinc-400" />
                      <span className="truncate">{c.certificate_title || c.filename}</span>
                    </span>
                    <StatusPill value={c.status} />
                  </div>
                  <div className="mt-1 truncate text-[11px] text-zinc-500">
                    {c.issuing_organization || "Needs verification"} &middot; {c.filename}
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Right: Preview + Verification & Draft Editor */}
        <div className="min-w-0 space-y-4 lg:col-span-2">
          {selected ? (
            <>
              {/* Certificate File Preview */}
              <div className="rounded-lg border border-zinc-800 bg-[#121215] p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800/80 pb-2.5">
                  <div className="flex min-w-0 items-center gap-2">
                    <Eye className="h-3.5 w-3.5 shrink-0 text-zinc-400" />
                    <span className="truncate text-xs font-semibold text-zinc-200">
                      File Preview: {selected.filename}
                    </span>
                  </div>
                  <span className="font-mono text-[11px] text-zinc-500">
                    {(selected.file_size_bytes / 1024).toFixed(0)} KB &middot; {selected.mime_type}
                  </span>
                </div>
                {previewLoading ? (
                  <div className="py-8 text-center text-xs text-zinc-500">
                    Rendering certificate preview...
                  </div>
                ) : preview?.data_url ? (
                  <div className="flex justify-center rounded-md border border-zinc-800 bg-[#0c0c0e] p-2">
                    <img
                      src={preview.data_url}
                      alt={selected.certificate_title || selected.filename}
                      className="max-h-64 w-auto rounded object-contain"
                    />
                  </div>
                ) : (
                  <div className="rounded-md border border-zinc-800 bg-[#0c0c0e] px-3 py-4 text-xs text-zinc-500">
                    {preview?.note || "Visual preview unavailable for this file."}
                  </div>
                )}
              </div>

              <form
                onSubmit={(e) => void handleVerifyAndGenerate(e)}
                className="rounded-lg border border-zinc-800 bg-[#121215] p-4 space-y-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800/80 pb-3">
                  <div className="min-w-0">
                    <h2 className="text-sm font-semibold text-zinc-100">
                      Extracted Certificate Metadata
                    </h2>
                    <p className="truncate text-[11px] text-zinc-400">
                      Method: {selected.extraction_method} &middot;{" "}
                      {selected.confidence_notes || "Verify details before publishing."}
                    </p>
                  </div>
                  <StatusPill
                    value={selected.needs_verification ? "needs_review" : "granted"}
                    label={selected.needs_verification ? "Needs Verification" : "Verified"}
                  />
                </div>

                {selected.uncertain_fields.length > 0 && (
                  <div className="rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
                    Uncertain fields detected ({selected.uncertain_fields.join(", ")}). Review and save below before generating your draft.
                  </div>
                )}

                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label className="mb-1 block text-xs text-zinc-400">Certificate Title *</label>
                    <input
                      required
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                      className={inputCls}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs text-zinc-400">Issuing Organization *</label>
                    <input
                      required
                      value={issuer}
                      onChange={(e) => setIssuer(e.target.value)}
                      className={inputCls}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs text-zinc-400">Recipient Name</label>
                    <input
                      value={recipient}
                      onChange={(e) => setRecipient(e.target.value)}
                      className={inputCls}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs text-zinc-400">Issue Date</label>
                    <input
                      value={issueDate}
                      onChange={(e) => setIssueDate(e.target.value)}
                      className={inputCls}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs text-zinc-400">Credential ID</label>
                    <input
                      value={credId}
                      onChange={(e) => setCredId(e.target.value)}
                      className={inputCls}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs text-zinc-400">
                      Skills &amp; Topics (comma-separated)
                    </label>
                    <input
                      value={skillsText}
                      onChange={(e) => setSkillsText(e.target.value)}
                      className={inputCls}
                    />
                  </div>
                </div>

                {selected.raw_text && (
                  <details className="rounded-md border border-zinc-800 bg-[#0c0c0e] p-3 text-xs">
                    <summary className="cursor-pointer font-medium text-zinc-400 hover:text-zinc-200">
                      View Extracted OCR / PDF Text
                    </summary>
                    <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap font-mono text-[11px] text-zinc-300">
                      {selected.raw_text}
                    </pre>
                  </details>
                )}

                <div className="flex flex-wrap justify-end gap-2">
                  <button
                    type="submit"
                    disabled={busy || linkedPost?.status === "published"}
                    className="rounded-md bg-zinc-100 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-white disabled:opacity-50"
                  >
                    {busy ? "Processing..." : "Verify Fields & Generate Post"}
                  </button>
                </div>
              </form>

              {linkedPost && (
                <div className="rounded-lg border border-zinc-800 bg-[#121215] p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-semibold text-zinc-100">Generated LinkedIn Post</h3>
                    <StatusPill value={confirmOpen ? "awaiting_confirmation" : linkedPost.status} />
                  </div>
                  <textarea
                    rows={8}
                    value={draftBody}
                    disabled={linkedPost.status === "published" || linkedPost.status === "publishing"}
                    onChange={(e) => setDraftBody(e.target.value)}
                    className="w-full rounded-md border border-zinc-800 bg-[#0c0c0e] p-3 text-xs leading-relaxed text-zinc-100 outline-none focus:border-zinc-500"
                  />
                  <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-zinc-400">
                    <div className="min-w-0 truncate font-mono text-[11px]">
                      {linkedPost.linkedin_post_urn
                        ? `LinkedIn Post URN: ${linkedPost.linkedin_post_urn}`
                        : linkedPost.media_filename
                        ? `Attachment ready: ${linkedPost.media_filename}`
                        : `${draftBody.length} / 3000 characters`}
                    </div>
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
                          onClick={() => void runVerify()}
                          className="inline-flex items-center gap-1.5 rounded-md border border-zinc-700 bg-[#141418] px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800 disabled:opacity-50"
                        >
                          <RefreshCw className="h-3.5 w-3.5" />
                          Regenerate Post
                        </button>
                        <button
                          type="button"
                          disabled={busy || !draftBody.trim()}
                          onClick={() => void handlePreparePublishDialog()}
                          className="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                        >
                          <Send className="h-3.5 w-3.5" />
                          Publish to LinkedIn
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              )}
            </>
          ) : (
            <div className="rounded-lg border border-zinc-800 bg-[#121215] p-10 text-center text-xs text-zinc-500">
              Upload a certificate or select one from the list to preview the file, inspect OCR fields, and publish.
            </div>
          )}
        </div>
      </div>

      <ConfirmPublishModal
        open={confirmOpen}
        title="Confirm Certificate Achievement Post"
        subtitle={selected ? `Certificate: ${selected.certificate_title || selected.filename}` : undefined}
        content={formattedPreview}
        attachmentLabel={linkedPost?.media_filename || null}
        busy={busy}
        confirmLabel="Confirm & Publish"
        onConfirm={() => void handlePublishDraft()}
        onCancel={() => setConfirmOpen(false)}
      />
    </div>
  );
};
