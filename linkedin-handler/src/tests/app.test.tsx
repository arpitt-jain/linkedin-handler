import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { DashboardSummary } from "../types/desktop";

const mockDashboard: DashboardSummary = {
  account: {
    oauth_configured: true,
    client_id_preview: "77ab...xy",
    redirect_uri: "http://127.0.0.1:8765/api/linkedin/oauth/callback",
    connected: false,
    status: "not_connected",
    member_sub: null,
    person_urn: null,
    display_name: null,
    email: null,
    profile_picture_url: null,
    granted_scopes: [],
    missing_permissions: ["openid", "profile", "email", "w_member_social"],
    permissions: [
      {
        scope: "w_member_social",
        granted: false,
        status: "missing",
        description: "Publish posts as member",
      },
    ],
    can_publish: false,
    can_comment: false,
    supports_refresh: false,
    token_expires_at: null,
    token_expired: false,
    connected_at: null,
    last_error: null,
    reason: "No LinkedIn account is currently connected.",
  },
  ollama: {
    provider: "ollama",
    configured: true,
    available: true,
    connected: true,
    model_available: true,
    model_id: "qwen3.5:4b",
    base_url: "http://localhost:11434",
    installed_models: ["qwen3.5:4b"],
    reason: "Ollama is running and local model 'qwen3.5:4b' is ready.",
  },
  automation_paused: false,
  onboarding_completed: true,
  total_posts_published: 3,
  pending_drafts_count: 2,
  certificates_processed: 2,
  github_projects_processed: 1,
  scheduled_posts_count: 1,
  failed_publications_count: 0,
  failed_comments_count: 0,
  comments_submitted_count: 1,
  recent_posts: [],
  recent_audit_events: [],
};

const requestMock = vi.fn(async (endpoint: string): Promise<unknown> => {
  if (endpoint === "/api/dashboard") return mockDashboard;
  if (endpoint === "/api/account") return mockDashboard.account;
  if (endpoint === "/api/certificates") return [];
  if (endpoint === "/api/github/projects") return [];
  if (endpoint === "/api/posts") return [];
  if (endpoint === "/api/comments") return [];
  if (endpoint === "/api/settings") {
    return {
      pause_all_automation: false,
      auto_publish_certificates: false,
      auto_publish_github: false,
      auto_comment: false,
      default_tone: "authentic",
      preferred_language: "English",
      max_hashtags: 4,
      preferred_hashtags: [],
      blocked_hashtags: [],
      onboarding_completed: true,
      ollama_base_url: "http://localhost:11434",
      ollama_model: "qwen3.5:4b",
      github_token_configured: false,
      linkedin_client_configured: true,
      linkedin_redirect_uri: "http://127.0.0.1:8765/api/linkedin/oauth/callback",
      updated_at: new Date().toISOString(),
    };
  }
  if (endpoint === "/api/profile") {
    return {
      full_name: "Pratyush",
      headline: "Software Engineer",
      professional_background: "Local AI systems",
      skills: ["Python", "TypeScript"],
      preferred_tone: "authentic",
      writing_style: "concise",
      preferred_language: "English",
      project_history_summary: "",
      updated_at: new Date().toISOString(),
    };
  }
  if (endpoint.startsWith("/api/audit")) return [];
  if (endpoint === "/api/ollama/status" || endpoint === "/api/ai/status") return mockDashboard.ollama;
  if (endpoint === "/api/ai/setup") {
    return {
      hardware: {
        cpu_name: "12th Gen Intel Core i5-12500H",
        cpu_cores: 16,
        total_ram_gb: 16.0,
        available_ram_gb: 9.2,
        disk_free_gb: 80.0,
        gpu_name: "NVIDIA GeForce RTX 3050 Laptop GPU",
        gpu_vram_gb: 4.0,
        gpu_devices: [],
        recommended_model_id: "qwen3.5-4b-q4_k_m",
        recommendation_reason: "Detected 16.0 GB RAM and RTX 3050: Qwen 3.5 4B (Q4_K_M) fits comfortably.",
        models_dir: "C:\\Users\\test\\AppData\\Local\\LinkedInHandler\\models",
      },
      models: [
        {
          model_id: "qwen3.5-4b-q4_k_m",
          display_name: "Qwen 3.5 4B (Q4_K_M)",
          family: "Qwen3.5",
          quantization: "Q4_K_M",
          repo_id: "unsloth/Qwen3.5-4B-GGUF",
          filename: "Qwen3.5-4B-Q4_K_M.gguf",
          size_bytes: 2740937888,
          sha256: "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4",
          min_ram_gb: 8.0,
          recommended_vram_gb: 3.5,
          description: "Best quality local model",
          installed: true,
          verified: true,
          integrity_note: "Verified",
          partial_bytes: 0,
          file_path: "C:\\Users\\test\\AppData\\Local\\LinkedInHandler\\models\\Qwen3.5-4B-Q4_K_M.gguf",
        },
      ],
      runtime: mockDashboard.ollama,
      download: {
        model_id: null,
        phase: "idle",
        downloaded_bytes: 0,
        total_bytes: 0,
        percent: 0,
        speed_bps: 0,
        eta_seconds: null,
        sha256_verified: false,
        error_message: null,
        elapsed_seconds: 0,
      },
    };
  }
  return {};
});

Object.defineProperty(window, "desktopApi", {
  writable: true,
  value: {
    request: requestMock,
    uploadBytes: vi.fn(),
    uploadFilePath: vi.fn(),
    pickFile: vi.fn(),
    openExternal: vi.fn(),
    focusWindow: vi.fn(),
  },
});

describe("LinkedIn Handler Desktop Renderer", () => {
  beforeEach(() => {
    requestMock.mockClear();
  });

  it("renders dashboard metrics, Ollama readiness, and navigates across workspaces", async () => {
    const { default: App } = await import("../App");

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Posts Published")).toBeInTheDocument();
    });
    expect(screen.getByText("3")).toBeInTheDocument();
    expect(screen.getAllByText("qwen3.5:4b").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: /^Certificates$/i }));
    await waitFor(() => {
      expect(screen.getByText("Certificate-to-LinkedIn")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^GitHub Projects$/i }));
    await waitFor(() => {
      expect(screen.getByText("GitHub Project-to-LinkedIn")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Calendar$/i }));
    await waitFor(() => {
      expect(screen.getByText("Publishing Calendar & History")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Settings$/i }));
    await waitFor(() => {
      expect(screen.getByText("Personal Brand Profile")).toBeInTheDocument();
    });
    expect(screen.getByText("Security & Data Storage")).toBeInTheDocument();
  });

  it("runs async GitHub analysis with progress, keeps draft un-published, and requires two-step confirmation", async () => {
    const publishPayloads: Array<{ commentary?: string; confirm_publish?: boolean }> = [];
    const sampleDraftPost = {
      id: "post-gh-1",
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
      source_type: "github",
      source_id: "proj-gh-1",
      title: "FastAPI Launch",
      commentary: "𝗣𝗿𝗼𝗷𝗲𝗰𝘁 𝗢𝘃𝗲𝗿𝘃𝗶𝗲𝘄\n\nBuilt with FastAPI.\n\nhttps://github.com/fastapi/fastapi",
      hashtags: ["#FastAPI"],
      media_kind: null,
      media_filename: null,
      media_content_type: null,
      linkedin_media_urn: null,
      status: "draft",
      auto_triggered: false,
      scheduled_at: null,
      published_at: null,
      linkedin_post_urn: null,
      api_status: null,
      error_message: null,
      retry_count: 0,
      ambiguous_outcome: false,
    };
    const sampleProject = {
      id: "proj-gh-1",
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
      repo_url: "https://github.com/fastapi/fastapi",
      repo_full_name: "fastapi/fastapi",
      is_private: false,
      default_branch: "master",
      description: "FastAPI web framework",
      purpose: "High-performance APIs",
      problem_solved: "Type-safe Python APIs",
      key_features: ["OpenAPI generation"],
      technologies: ["Python"],
      technical_work: ["Starlette integration"],
      releases: [],
      evidence_items: [],
      repo_snapshot_hash: "abc123",
      post_id: "post-gh-1",
      status: "draft_ready",
      error_message: null,
    };

    let pollCount = 0;
    let analyzedDone = false;
    requestMock.mockImplementation(async (endpoint: string, _method?: string, body?: unknown) => {
      if (endpoint === "/api/dashboard") return mockDashboard;
      if (endpoint === "/api/github/projects") return analyzedDone ? [sampleProject] : [];
      if (endpoint === "/api/posts") return analyzedDone ? [sampleDraftPost] : [];
      if (endpoint === "/api/github/analyze/start") {
        return {
          job_id: "job-123",
          status: "running",
          stage_key: "fetching_repository",
          stage_label: "Fetching Repository",
          description: "Retrieving repository metadata and releases from GitHub API.",
          step_index: 1,
          total_steps: 6,
        };
      }
      if (endpoint === "/api/github/analyze/status/job-123") {
        pollCount += 1;
        if (pollCount === 1) {
          return {
            job_id: "job-123",
            repo_url: "https://github.com/fastapi/fastapi",
            status: "running",
            stage_key: "analyzing_project",
            stage_label: "Analysing Project",
            description: "Running local Ollama qwen3.5:4b Project Intelligence extraction.",
            step_index: 4,
            total_steps: 6,
            elapsed_seconds: 1.2,
            error_code: null,
            error_message: null,
            result: null,
          };
        }
        analyzedDone = true;
        return {
          job_id: "job-123",
          repo_url: "https://github.com/fastapi/fastapi",
          status: "completed",
          stage_key: "completed",
          stage_label: "Draft Ready",
          description: "GitHub repository analyzed. Draft ready for your review and explicit confirmation.",
          step_index: 6,
          total_steps: 6,
          elapsed_seconds: 2.5,
          error_code: null,
          error_message: null,
          result: {
            project: sampleProject,
            post: sampleDraftPost,
            duplicate_detected: false,
            auto_published: false,
            message: "GitHub repository analyzed. Draft ready for your review and explicit confirmation.",
          },
        };
      }
      if (endpoint === "/api/posts/format") {
        return { formatted_text: "𝗣𝗿𝗼𝗷𝗲𝗰𝘁 𝗢𝘃𝗲𝗿𝘃𝗶𝗲𝘄\n\nEdited cleanly" };
      }
      if (endpoint === "/api/posts/post-gh-1/publish") {
        publishPayloads.push(body as { commentary?: string; confirm_publish?: boolean });
        return {
          ...sampleDraftPost,
          status: "published",
          linkedin_post_urn: "urn:li:share:999888",
        };
      }
      return {};
    });

    const { default: App } = await import("../App");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Posts Published")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^GitHub Projects$/i }));
    await waitFor(() => {
      expect(screen.getByText("GitHub Project-to-LinkedIn")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByPlaceholderText("https://github.com/owner/repository"), {
      target: { value: "https://github.com/fastapi/fastapi" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Analyze & Draft Announcement/i }));

    // Draft appears without publishing automatically
    await waitFor(() => {
      expect(screen.getByText("LinkedIn Project Announcement Draft")).toBeInTheDocument();
    });
    expect(publishPayloads).toHaveLength(0);

    // Step 1 click: opens second confirmation modal with formatted text
    fireEvent.click(screen.getByRole("button", { name: /Publish Announcement/i }));
    await waitFor(() => {
      expect(screen.getByRole("dialog", { name: /Confirm GitHub Project Announcement/i })).toBeInTheDocument();
    });
    expect(publishPayloads).toHaveLength(0);

    // Step 2 click: explicit confirmation sends request to publish API
    fireEvent.click(screen.getByRole("button", { name: /Confirm & Publish/i }));
    await waitFor(() => {
      expect(publishPayloads).toHaveLength(1);
    });
    expect(publishPayloads[0]?.confirm_publish).toBe(true);
    expect(publishPayloads[0]?.commentary).not.toContain("**");
  });

  it("unwraps async IPC output-limit errors cleanly and shows Retry Analysis on GitHub page", async () => {
    requestMock.mockImplementation(async (endpoint: string) => {
      if (endpoint === "/api/dashboard") return mockDashboard;
      if (endpoint === "/api/github/projects") return [];
      if (endpoint === "/api/github/analyze/start") {
        return {
          ok: false,
          error: {
            code: "ai_output_limit",
            message: "AI generation reached its output limit even after retrying with a shorter response.",
            status: 502,
          },
        };
      }
      return {};
    });

    const { default: App } = await import("../App");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Posts Published")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^GitHub Projects$/i }));
    await waitFor(() => {
      expect(screen.getByText("GitHub Project-to-LinkedIn")).toBeInTheDocument();
    });

    const urlInput = screen.getByPlaceholderText("https://github.com/owner/repository");
    fireEvent.change(urlInput, { target: { value: "https://github.com/fastapi/fastapi" } });
    fireEvent.click(screen.getByRole("button", { name: /Analyze & Draft Announcement/i }));

    await waitFor(() => {
      expect(screen.getByText(/AI generation reached its output limit/i)).toBeInTheDocument();
    });
    expect(screen.queryByText(/Error invoking remote method/i)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Retry Analysis/i })).toBeInTheDocument();
  });

  it("shows CONNECTED profile independently of historical oauth.denied events and filters audit trail", async () => {
    const connectedAccount = {
      ...mockDashboard.account,
      connected: true,
      status: "connected",
      display_name: "Pratyush Raj Srivastava",
      email: "pratyush@example.com",
      person_urn: "urn:li:person:abc123",
      granted_scopes: ["openid", "profile", "email", "w_member_social"],
      missing_permissions: [],
      can_publish: true,
      can_comment: true,
      connected_at: "2026-12-22T10:54:56Z",
      last_error: null,
      reason: "Connected to LinkedIn and authorized for publishing.",
    };
    const historicalAudit = [
      {
        id: "ev-conn-latest",
        created_at: "2026-12-22T10:54:56Z",
        action: "linkedin.oauth.connected",
        resource_type: "linkedin_connection",
        resource_id: "primary",
        status: "success",
        details: {
          display_name: "Pratyush Raj Srivastava",
          granted_scopes: ["openid", "profile", "email", "w_member_social"],
        },
      },
      {
        id: "ev-denied-old",
        created_at: "2026-12-22T10:47:48Z",
        action: "linkedin.oauth.denied",
        resource_type: "linkedin_connection",
        resource_id: "primary",
        status: "error",
        details: { reason: "The requested permission scope is not valid" },
      },
    ];

    requestMock.mockImplementation(async (endpoint: string) => {
      if (endpoint === "/api/dashboard") {
        return {
          ...mockDashboard,
          account: connectedAccount,
          recent_audit_events: historicalAudit,
        };
      }
      if (endpoint === "/api/account") return connectedAccount;
      if (endpoint.startsWith("/api/audit")) return historicalAudit;
      if (endpoint === "/api/settings") {
        return {
          pause_all_automation: false,
          auto_publish_certificates: false,
          auto_publish_github: false,
          auto_comment: false,
          default_tone: "authentic",
          preferred_language: "English",
          max_hashtags: 4,
          preferred_hashtags: [],
          blocked_hashtags: [],
          onboarding_completed: true,
          ollama_base_url: "http://127.0.0.1:11435",
          ollama_model: "qwen3.5:4b",
          github_token_configured: false,
          linkedin_client_configured: true,
          linkedin_redirect_uri: "http://127.0.0.1:8765/api/linkedin/oauth/callback",
          updated_at: new Date().toISOString(),
        };
      }
      if (endpoint === "/api/profile") {
        return {
          full_name: "Pratyush Raj Srivastava",
          headline: "",
          professional_background: "",
          skills: [],
          preferred_tone: "authentic",
          writing_style: "concise",
          preferred_language: "English",
          project_history_summary: "",
          updated_at: new Date().toISOString(),
        };
      }
      if (endpoint === "/api/ai/setup") {
        return {
          hardware: {
            cpu_name: "x64",
            cpu_cores: 8,
            total_ram_gb: 16,
            available_ram_gb: 10,
            disk_free_gb: 50,
            gpu_name: null,
            gpu_vram_gb: 0,
            gpu_devices: [],
            recommended_model_id: "qwen3.5-4b-q4_k_m",
            recommendation_reason: "OK",
            models_dir: "C:\\models",
          },
          models: [],
          runtime: mockDashboard.ollama,
          download: {
            model_id: null,
            phase: "idle",
            downloaded_bytes: 0,
            total_bytes: 0,
            percent: 0,
            speed_bps: 0,
            eta_seconds: null,
            sha256_verified: false,
            error_message: null,
            elapsed_seconds: 0,
          },
        };
      }
      return {};
    });

    const { default: App } = await import("../App");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("CONNECTED")).toBeInTheDocument();
    });
    expect(screen.getAllByText("Pratyush Raj Srivastava").length).toBeGreaterThan(0);
    expect(screen.getByText("Latest Connection")).toBeInTheDocument();
    expect(screen.getByText("Historical Event")).toBeInTheDocument();
    expect(screen.getByText(/The requested permission scope is not valid/)).toBeInTheDocument();

    // Filter controls on Dashboard audit activity
    fireEvent.click(screen.getByRole("tab", { name: /Errors \(1\)/i }));
    expect(screen.getByText("linkedin.oauth.denied")).toBeInTheDocument();
    expect(screen.queryByText("linkedin.oauth.connected")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /Successful \(1\)/i }));
    expect(screen.getByText("linkedin.oauth.connected")).toBeInTheDocument();
    expect(screen.queryByText("linkedin.oauth.denied")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /All \(2\)/i }));
    expect(screen.getByText("linkedin.oauth.denied")).toBeInTheDocument();
    expect(screen.getByText("linkedin.oauth.connected")).toBeInTheDocument();

    // Account page clearly shows CONNECTED + profile name and None for current error
    fireEvent.click(screen.getByRole("button", { name: /^LinkedIn Account$/i }));
    await waitFor(() => {
      expect(screen.getByText(/Current Connection Error:/i)).toBeInTheDocument();
    });
    expect(screen.getByText("None")).toBeInTheDocument();
    expect(screen.getByText("CONNECTED")).toBeInTheDocument();
  });

  it("handles disconnected account with past success and expired token states cleanly", async () => {
    const expiredAccount = {
      ...mockDashboard.account,
      connected: false,
      status: "expired",
      token_expired: true,
      last_error: "LinkedIn access token expired. Reconnect or refresh your account.",
      reason: "LinkedIn access token expired. Reconnect or refresh your account.",
    };
    const pastSuccessAudit = [
      {
        id: "ev-past-ok",
        created_at: "2026-12-20T10:00:00Z",
        action: "linkedin.oauth.connected",
        resource_type: "linkedin_connection",
        resource_id: "primary",
        status: "success",
        details: { display_name: "Pratyush Raj Srivastava" },
      },
    ];

    requestMock.mockImplementation(async (endpoint: string) => {
      if (endpoint === "/api/dashboard") {
        return {
          ...mockDashboard,
          account: {
            ...mockDashboard.account,
            connected: false,
            status: "disconnected",
            reason: "No LinkedIn account is currently connected.",
          },
          recent_audit_events: pastSuccessAudit,
        };
      }
      if (endpoint === "/api/account") return expiredAccount;
      return {};
    });

    const { default: App } = await import("../App");
    const { unmount } = render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Not Connected")).toBeInTheDocument();
    });
    // Must never show CONNECTED from historical audit event alone
    expect(screen.queryByText("CONNECTED")).not.toBeInTheDocument();
    unmount();

    // Now render with expired token status from connection record
    requestMock.mockImplementation(async (endpoint: string) => {
      if (endpoint === "/api/dashboard") {
        return {
          ...mockDashboard,
          account: expiredAccount,
          recent_audit_events: pastSuccessAudit,
        };
      }
      return {};
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Session Expired")).toBeInTheDocument();
    });
    expect(screen.getByText("Expired — Reconnect")).toBeInTheDocument();
  });
});
