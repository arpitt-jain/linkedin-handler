export type NavPage =
  | "dashboard"
  | "account"
  | "certificates"
  | "github"
  | "posts"
  | "calendar"
  | "comments"
  | "settings";

export interface PermissionCapability {
  scope: string;
  granted: boolean;
  status: "granted" | "missing" | "restricted_by_linkedin";
  description: string;
}

export interface LinkedInAccountStatus {
  oauth_configured: boolean;
  client_id_preview: string | null;
  redirect_uri: string;
  connected: boolean;
  status: string;
  member_sub: string | null;
  person_urn: string | null;
  display_name: string | null;
  email: string | null;
  profile_picture_url: string | null;
  granted_scopes: string[];
  missing_permissions: string[];
  permissions: PermissionCapability[];
  can_publish: boolean;
  can_comment: boolean;
  supports_refresh: boolean;
  token_expires_at: string | null;
  token_expired: boolean;
  connected_at: string | null;
  last_error: string | null;
  reason: string;
}

export interface OllamaStatus {
  provider: string;
  configured: boolean;
  available: boolean;
  connected: boolean;
  model_available: boolean;
  model_id: string | null;
  base_url: string | null;
  installed_models: string[];
  reason: string;
  state?: string;
  runtime_available?: boolean;
  model_installed?: boolean;
  model_verified?: boolean;
  inference_verified?: boolean;
  gpu_mode?: string;
  last_benchmark?: {
    model_id?: string;
    latency_ms?: number;
    completion_tokens?: number;
    tokens_per_sec?: number;
    gpu_mode?: string;
  } | null;
  last_error?: string | null;
  models_dir?: string | null;
}

export interface HardwareInfo {
  cpu_name: string;
  cpu_cores: number;
  total_ram_gb: number;
  available_ram_gb: number;
  disk_free_gb: number;
  gpu_name: string | null;
  gpu_vram_gb: number;
  gpu_devices: Array<{
    id: string;
    name: string;
    total_vram_mb: number;
    free_vram_mb: number;
  }>;
  recommended_model_id: string;
  recommendation_reason: string;
  models_dir: string;
}

export interface CatalogModel {
  model_id: string;
  display_name: string;
  family: string;
  quantization: string;
  repo_id: string;
  filename: string;
  size_bytes: number;
  sha256: string;
  min_ram_gb: number;
  recommended_vram_gb: number;
  description: string;
  installed: boolean;
  verified: boolean;
  integrity_note: string;
  partial_bytes: number;
  file_path: string | null;
}

export interface ModelDownloadStatus {
  model_id: string | null;
  phase:
    | "idle"
    | "downloading"
    | "paused"
    | "verifying"
    | "starting_runtime"
    | "testing_inference"
    | "ready"
    | "error";
  downloaded_bytes: number;
  total_bytes: number;
  percent: number;
  speed_bps: number;
  eta_seconds: number | null;
  sha256_verified: boolean;
  error_message: string | null;
  elapsed_seconds: number;
}

export interface AISetupOverview {
  hardware: HardwareInfo;
  models: CatalogModel[];
  runtime: OllamaStatus;
  download: ModelDownloadStatus;
}

export interface PostRecord {
  id: string;
  created_at: string;
  updated_at: string;
  source_type: string;
  source_id: string | null;
  title: string;
  commentary: string;
  hashtags: string[];
  media_kind: string | null;
  media_filename: string | null;
  media_content_type: string | null;
  linkedin_media_urn: string | null;
  status: string;
  auto_triggered: boolean;
  scheduled_at: string | null;
  published_at: string | null;
  linkedin_post_urn: string | null;
  api_status: number | null;
  error_message: string | null;
  retry_count: number;
  ambiguous_outcome: boolean;
}

export interface CertificateRecord {
  id: string;
  created_at: string;
  updated_at: string;
  filename: string;
  file_hash: string;
  mime_type: string;
  file_size_bytes: number;
  extraction_method: string;
  raw_text: string;
  certificate_title: string;
  issuing_organization: string;
  recipient_name: string;
  issue_date: string;
  credential_id: string;
  skills_topics: string[];
  uncertain_fields: string[];
  needs_verification: boolean;
  confidence_notes: string;
  attach_certificate_file: boolean;
  post_id: string | null;
  status: string;
  error_message: string | null;
}

export interface CertificatePreview {
  filename: string;
  mime_type: string;
  data_url: string | null;
  note: string;
}

export interface CertificateProcessResponse {
  certificate: CertificateRecord;
  post: PostRecord | null;
  duplicate_detected: boolean;
  auto_published: boolean;
  message: string;
}

export interface GitHubProjectRecord {
  id: string;
  created_at: string;
  updated_at: string;
  repo_url: string;
  repo_full_name: string;
  is_private: boolean;
  default_branch: string;
  description: string;
  purpose: string;
  problem_solved: string;
  key_features: string[];
  technologies: string[];
  technical_work: string[];
  releases: string[];
  evidence_items: Array<{
    category: string;
    claim_text: string;
    source_reference: string;
    provenance: string;
  }>;
  repo_snapshot_hash: string;
  post_id: string | null;
  status: string;
  error_message: string | null;
}

export interface GitHubAnalyzeResponse {
  project: GitHubProjectRecord;
  post: PostRecord | null;
  duplicate_detected: boolean;
  auto_published: boolean;
  message: string;
}

export interface GitHubAnalyzeJobStart {
  job_id: string;
  status: string;
  stage_key: string;
  stage_label: string;
  description: string;
  step_index: number;
  total_steps: number;
}

export interface GitHubAnalyzeJobStatus {
  job_id: string;
  repo_url: string;
  status: "running" | "completed" | "failed";
  stage_key: string;
  stage_label: string;
  description: string;
  step_index: number;
  total_steps: number;
  elapsed_seconds: number;
  error_code: string | null;
  error_message: string | null;
  result: GitHubAnalyzeResponse | null;
}

export interface CommentRecord {
  id: string;
  created_at: string;
  updated_at: string;
  post_url: string;
  target_post_urn: string;
  context_text: string;
  writing_style: string;
  comment_text: string;
  ai_options: Array<{
    tone: string;
    title: string;
    body: string;
    rationale: string;
  }>;
  status: string;
  auto_triggered: boolean;
  linkedin_comment_urn: string | null;
  api_status: number | null;
  error_message: string | null;
  submitted_at: string | null;
}

export interface AutomationSettings {
  pause_all_automation: boolean;
  auto_publish_certificates: boolean;
  auto_publish_github: boolean;
  auto_comment: boolean;
  default_tone: string;
  preferred_language: string;
  max_hashtags: number;
  preferred_hashtags: string[];
  blocked_hashtags: string[];
  onboarding_completed: boolean;
  ollama_base_url: string;
  ollama_model: string;
  github_token_configured: boolean;
  linkedin_client_configured: boolean;
  linkedin_redirect_uri: string;
  updated_at: string;
}

export interface PersonalBrandProfile {
  full_name: string;
  headline: string;
  professional_background: string;
  skills: string[];
  preferred_tone: string;
  writing_style: string;
  preferred_language: string;
  project_history_summary: string;
  updated_at: string;
}

export interface AuditEvent {
  id: string;
  created_at: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  status: string;
  details: Record<string, unknown>;
}

export interface DashboardSummary {
  account: LinkedInAccountStatus;
  ollama: OllamaStatus;
  automation_paused: boolean;
  onboarding_completed: boolean;
  total_posts_published: number;
  pending_drafts_count: number;
  certificates_processed: number;
  github_projects_processed: number;
  scheduled_posts_count: number;
  failed_publications_count: number;
  failed_comments_count: number;
  comments_submitted_count: number;
  recent_posts: PostRecord[];
  recent_audit_events: AuditEvent[];
}

export interface PickedFileInfo {
  filePath: string;
  filename: string;
  sizeBytes: number;
}

declare global {
  interface Window {
    desktopApi: {
      request: <T = unknown>(endpoint: string, method?: string, body?: unknown) => Promise<T>;
      uploadBytes: <T = unknown>(
        endpoint: string,
        filename: string,
        bytes: Uint8Array,
        fields?: Record<string, string>
      ) => Promise<T>;
      uploadFilePath: <T = unknown>(
        endpoint: string,
        filePath: string,
        fields?: Record<string, string>
      ) => Promise<T>;
      pickFile: (
        title: string,
        filters: Array<{ name: string; extensions: string[] }>
      ) => Promise<PickedFileInfo | null>;
      openExternal: (url: string) => Promise<boolean>;
      focusWindow: () => Promise<boolean>;
    };
  }
}
