import type {
  AISetupOverview,
  AuditEvent,
  AutomationSettings,
  CertificatePreview,
  CertificateProcessResponse,
  CertificateRecord,
  CommentRecord,
  DashboardSummary,
  GitHubAnalyzeJobStart,
  GitHubAnalyzeJobStatus,
  GitHubAnalyzeResponse,
  GitHubProjectRecord,
  LinkedInAccountStatus,
  ModelDownloadStatus,
  OllamaStatus,
  PersonalBrandProfile,
  PickedFileInfo,
  PostRecord,
} from "../types/desktop";

const rawApi = window.desktopApi;

export class DesktopApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(message: string, code = "backend_error", status = 500) {
    super(message);
    this.name = "DesktopApiError";
    this.code = code;
    this.status = status;
  }
}

export function isOutputLimitError(err: unknown): boolean {
  if (err instanceof DesktopApiError) {
    return err.code === "ai_output_limit" || err.code === "ai_incomplete_response";
  }
  if (err instanceof Error) {
    const msg = err.message.toLowerCase();
    return msg.includes("output limit") || msg.includes("did not complete (length)");
  }
  return false;
}

type IpcEnvelope<T> =
  | { ok: true; data: T }
  | { ok: false; error: { code?: string; message?: string; status?: number } };

function unwrapIpc<T>(res: T | IpcEnvelope<T>): T {
  if (res && typeof res === "object" && "ok" in res) {
    const env = res as IpcEnvelope<T>;
    if (!env.ok) {
      throw new DesktopApiError(
        env.error?.message || "Local backend request failed.",
        env.error?.code || "backend_error",
        env.error?.status || 500
      );
    }
    return env.data;
  }
  return res as T;
}

const api = {
  request: async <T = unknown>(endpoint: string, method?: string, body?: unknown): Promise<T> =>
    unwrapIpc(await rawApi.request<T | IpcEnvelope<T>>(endpoint, method, body)),
  uploadBytes: async <T = unknown>(
    endpoint: string,
    filename: string,
    bytes: Uint8Array,
    fields?: Record<string, string>
  ): Promise<T> =>
    unwrapIpc(await rawApi.uploadBytes<T | IpcEnvelope<T>>(endpoint, filename, bytes, fields)),
  uploadFilePath: async <T = unknown>(
    endpoint: string,
    filePath: string,
    fields?: Record<string, string>
  ): Promise<T> =>
    unwrapIpc(await rawApi.uploadFilePath<T | IpcEnvelope<T>>(endpoint, filePath, fields)),
  pickFile: rawApi.pickFile,
  openExternal: rawApi.openExternal,
  focusWindow: rawApi.focusWindow,
};

export const desktopClient = {
  getDashboard: () => api.request<DashboardSummary>("/api/dashboard"),
  getOllamaStatus: () => api.request<OllamaStatus>("/api/ollama/status"),
  getAiSetupOverview: () => api.request<AISetupOverview>("/api/ai/setup"),
  startModelDownload: (modelId: string) =>
    api.request<ModelDownloadStatus>("/api/ai/models/download", "POST", { model_id: modelId }),
  pauseModelDownload: () =>
    api.request<ModelDownloadStatus>("/api/ai/models/download/pause", "POST"),
  cancelModelDownload: () =>
    api.request<ModelDownloadStatus>("/api/ai/models/download/cancel", "POST"),
  getModelDownloadStatus: () =>
    api.request<ModelDownloadStatus>("/api/ai/models/download/status"),
  verifyModelIntegrity: (modelId: string, forceFullHash = true) =>
    api.request<{ model_id: string; verified: boolean; note: string }>("/api/ai/models/verify", "POST", {
      model_id: modelId,
      force_full_hash: forceFullHash,
    }),
  activateModel: (modelId: string) =>
    api.request<OllamaStatus>("/api/ai/models/activate", "POST", { model_id: modelId }),
  deleteModel: (modelId: string) =>
    api.request<{ deleted: boolean; model_id: string }>(`/api/ai/models/${encodeURIComponent(modelId)}`, "DELETE"),
  startAiRuntime: () => api.request<OllamaStatus>("/api/ai/runtime/start", "POST"),
  runTestInference: () =>
    api.request<{ ok: boolean; benchmark: Record<string, unknown> }>("/api/ai/runtime/test-inference", "POST"),

  // Account & OAuth
  getAccountStatus: () => api.request<LinkedInAccountStatus>("/api/account"),
  saveLinkedInAppConfig: (payload: {
    client_id?: string;
    client_secret?: string;
    redirect_uri?: string;
  }) => api.request<LinkedInAccountStatus>("/api/account/config", "PUT", payload),
  startLinkedInOAuth: () =>
    api.request<{ authorization_url: string; expires_in_seconds: number }>(
      "/api/linkedin/oauth/start",
      "POST"
    ),
  refreshLinkedInToken: () =>
    api.request<LinkedInAccountStatus>("/api/linkedin/oauth/refresh", "POST"),
  disconnectLinkedIn: () =>
    api.request<LinkedInAccountStatus>("/api/linkedin/disconnect", "POST"),
  openExternalUrl: (url: string) => api.openExternal(url),
  focusWindow: () => api.focusWindow(),

  // Native File Picker
  pickFile: (
    title: string,
    filters: Array<{ name: string; extensions: string[] }>
  ): Promise<PickedFileInfo | null> => api.pickFile(title, filters),

  // Certificates
  listCertificates: () => api.request<CertificateRecord[]>("/api/certificates"),
  uploadCertificatePath: (filePath: string, attachFile: boolean) =>
    api.uploadFilePath<CertificateProcessResponse>("/api/certificates/upload", filePath, {
      attach_certificate_file: String(attachFile),
    }),
  uploadCertificateFile: async (file: File, attachFile: boolean) => {
    const buf = new Uint8Array(await file.arrayBuffer());
    return api.uploadBytes<CertificateProcessResponse>(
      "/api/certificates/upload",
      file.name,
      buf,
      { attach_certificate_file: String(attachFile) }
    );
  },
  verifyCertificate: (
    certId: string,
    payload: {
      certificate_title: string;
      issuing_organization: string;
      recipient_name: string;
      issue_date: string;
      credential_id: string;
      skills_topics: string[];
      attach_certificate_file: boolean;
      regenerate_post: boolean;
      auto_publish_if_enabled: boolean;
    }
  ) =>
    api.request<CertificateProcessResponse>(
      `/api/certificates/${certId}/verify`,
      "POST",
      payload
    ),
  getCertificatePreview: (certId: string) =>
    api.request<CertificatePreview>(`/api/certificates/${certId}/preview`),

  // GitHub
  listGitHubProjects: () => api.request<GitHubProjectRecord[]>("/api/github/projects"),
  analyzeGitHubProject: (payload: {
    repo_url: string;
    user_notes: string;
    force_regenerate: boolean;
  }) => api.request<GitHubAnalyzeResponse>("/api/github/analyze", "POST", payload),
  startGitHubAnalysis: (payload: {
    repo_url: string;
    user_notes: string;
    force_regenerate: boolean;
  }) => api.request<GitHubAnalyzeJobStart>("/api/github/analyze/start", "POST", payload),
  getGitHubAnalysisStatus: (jobId: string) =>
    api.request<GitHubAnalyzeJobStatus>(`/api/github/analyze/status/${encodeURIComponent(jobId)}`),

  // Posts
  listPosts: (statusFilter?: string) =>
    api.request<PostRecord[]>(
      statusFilter ? `/api/posts?status_filter=${encodeURIComponent(statusFilter)}` : "/api/posts"
    ),
  createManualPost: (payload: { title: string; commentary: string; hashtags: string[] }) =>
    api.request<PostRecord>("/api/posts", "POST", payload),
  generateAiPost: (payload: {
    topic: string;
    post_format: string;
    tone?: string;
    user_notes: string;
  }) => api.request<PostRecord>("/api/posts/generate", "POST", payload),
  updatePost: (
    postId: string,
    payload: { title?: string; commentary?: string; hashtags?: string[] }
  ) => api.request<PostRecord>(`/api/posts/${postId}`, "PATCH", payload),
  formatPostPreview: (text: string) =>
    api.request<{ formatted_text: string }>("/api/posts/format", "POST", { text }),
  discardPost: (postId: string) => api.request<null>(`/api/posts/${postId}`, "DELETE"),
  attachPostMediaPath: (postId: string, filePath: string) =>
    api.uploadFilePath<PostRecord>(`/api/posts/${postId}/media`, filePath),
  attachPostMediaFile: async (postId: string, file: File) => {
    const buf = new Uint8Array(await file.arrayBuffer());
    return api.uploadBytes<PostRecord>(`/api/posts/${postId}/media`, file.name, buf);
  },
  removePostMedia: (postId: string) =>
    api.request<PostRecord>(`/api/posts/${postId}/media`, "DELETE"),
  publishPost: (postId: string, commentary?: string) =>
    api.request<PostRecord>(`/api/posts/${postId}/publish`, "POST", {
      confirm_publish: true,
      commentary,
    }),
  schedulePost: (postId: string, scheduledAtIso: string, commentary?: string) =>
    api.request<PostRecord>(`/api/posts/${postId}/schedule`, "POST", {
      confirm_publish: true,
      scheduled_at: scheduledAtIso,
      commentary,
    }),
  cancelScheduledPost: (postId: string) =>
    api.request<PostRecord>(`/api/posts/${postId}/cancel`, "POST"),
  retryFailedPost: (postId: string, confirmAmbiguousRetry = false) =>
    api.request<PostRecord>(`/api/posts/${postId}/retry`, "POST", {
      confirm_ambiguous_retry: confirmAmbiguousRetry,
    }),

  // Comments
  listComments: () => api.request<CommentRecord[]>("/api/comments"),
  generateComment: (payload: {
    post_url: string;
    context_text: string;
    writing_style: string;
    user_perspective: string;
    auto_publish_if_enabled: boolean;
  }) => api.request<CommentRecord>("/api/comments/generate", "POST", payload),
  createManualComment: (payload: {
    post_url: string;
    context_text: string;
    writing_style: string;
    comment_text: string;
  }) => api.request<CommentRecord>("/api/comments", "POST", payload),
  updateComment: (commentId: string, payload: { comment_text: string; approve?: boolean }) =>
    api.request<CommentRecord>(`/api/comments/${commentId}`, "PATCH", payload),
  publishComment: (commentId: string) =>
    api.request<CommentRecord>(`/api/comments/${commentId}/publish`, "POST", {
      confirm_submit: true,
    }),
  retryComment: (commentId: string) =>
    api.request<CommentRecord>(`/api/comments/${commentId}/retry`, "POST"),

  // Settings & Audit
  getSettings: () => api.request<AutomationSettings>("/api/settings"),
  updateSettings: (payload: Partial<AutomationSettings> & {
    github_token?: string;
    clear_github_token?: boolean;
  }) => api.request<AutomationSettings>("/api/settings", "PATCH", payload),
  getProfile: () => api.request<PersonalBrandProfile>("/api/profile"),
  updateProfile: (payload: Partial<PersonalBrandProfile>) =>
    api.request<PersonalBrandProfile>("/api/profile", "PUT", payload),
  listAuditEvents: (limit = 100) => api.request<AuditEvent[]>(`/api/audit?limit=${limit}`),
};
