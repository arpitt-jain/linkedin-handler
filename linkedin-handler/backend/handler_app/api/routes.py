"""FastAPI endpoints for the LinkedIn Handler Windows desktop application."""

from __future__ import annotations

import html
import threading
import uuid

import httpx
from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from handler_app.api.deps import (
    get_certificate_service,
    get_comments_service,
    get_github_service,
    get_linkedin_service,
    get_optional_github_http_override,
    get_optional_ollama_override,
    get_posts_service,
    get_settings_service,
    verify_desktop_ipc,
)
from handler_app.config import DesktopSettings, get_desktop_settings
from handler_app.db import get_db
from handler_app.formatting import format_linkedin_post
from handler_app.github_progress import progress_store
from handler_app.models import (
    AuditEvent,
    CertificateRecord,
    CommentRecord,
    GitHubProjectRecord,
    PostRecord,
)
from handler_app.pilot_reuse import (
    AppError,
    DomainValidationError,
    NotFoundError,
    OllamaClient,
    redact_sensitive_text,
)
from handler_app.schemas import (
    AISetupOverviewRead,
    AuditEventRead,
    AutomationSettingsRead,
    AutomationSettingsUpdate,
    CatalogModelRead,
    CertificatePreviewRead,
    CertificateProcessResponse,
    CertificateRead,
    CertificateVerifyAndGenerateRequest,
    CommentCreateManualRequest,
    CommentGenerateRequest,
    CommentPublishRequest,
    CommentRead,
    CommentUpdateRequest,
    DashboardSummaryRead,
    GitHubAnalyzeJobStartResponse,
    GitHubAnalyzeJobStatusResponse,
    GitHubAnalyzeRequest,
    GitHubAnalyzeResponse,
    GitHubProjectRead,
    HardwareInfoRead,
    LinkedInAccountStatusRead,
    LinkedInAppConfigUpdate,
    LinkedInOAuthStartResponse,
    ModelActionRequest,
    ModelDownloadStatusRead,
    OllamaStatusRead,
    PersonalBrandProfileRead,
    PersonalBrandProfileUpdate,
    PostCreateRequest,
    PostFormatRequest,
    PostFormatResponse,
    PostGenerateRequest,
    PostPublishRequest,
    PostRead,
    PostRetryRequest,
    PostScheduleRequest,
    PostUpdateRequest,
)
from handler_app.services.certificate_service import CertificateService
from handler_app.services.comments_service import CommentsService
from handler_app.services.github_service import GitHubProjectService
from handler_app.services.linkedin_desktop_service import LinkedInDesktopService
from handler_app.services.llama_runtime import llama_runtime_manager, resolve_llama_server_binary
from handler_app.services.model_catalog import (
    delete_model_files,
    detect_hardware,
    get_model_spec,
    inspect_catalog_models,
    verify_model_integrity,
)
from handler_app.services.model_downloader import model_download_manager
from handler_app.services.posts_service import PostsService
from handler_app.services.settings_service import SettingsService

public_router = APIRouter(tags=["oauth-callback"])
protected_router = APIRouter(prefix="/api", dependencies=[Depends(verify_desktop_ipc)])


def _oauth_html_page(*, success: bool, title: str, message: str) -> str:
    accent = "#22c55e" if success else "#ef4444"
    escaped_title = html.escape(title)
    escaped_msg = html.escape(message)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>{escaped_title} — LinkedIn Handler</title>
  <style>
    body {{
      margin: 0; font-family: "Segoe UI", system-ui, sans-serif;
      background: #090d16; color: #e2e8f0;
      display: flex; align-items: center; justify-content: center; min-height: 100vh;
    }}
    .card {{
      background: #111827; border: 1px solid #1f2937; border-radius: 14px;
      padding: 32px; max-width: 480px; text-align: center;
      box-shadow: 0 20px 45px rgba(0,0,0,0.45);
    }}
    .badge {{
      display: inline-block; padding: 6px 12px; border-radius: 999px;
      background: {accent}22; color: {accent}; font-weight: 600; font-size: 13px;
      margin-bottom: 14px;
    }}
    h1 {{ margin: 0 0 10px; font-size: 22px; }}
    p {{ color: #94a3b8; line-height: 1.5; margin: 0 0 18px; }}
    .hint {{ font-size: 13px; color: #64748b; }}
  </style>
</head>
<body>
  <div class="card">
    <div class="badge">{"Authorization Complete" if success else "Authorization Failed"}</div>
    <h1>{escaped_title}</h1>
    <p>{escaped_msg}</p>
    <div class="hint">You can close this browser tab and return to the LinkedIn Handler desktop app.</div>
  </div>
</body>
</html>"""


@public_router.get("/api/linkedin/oauth/callback", response_class=HTMLResponse)
def linkedin_oauth_callback(
    code: str | None = Query(default=None),
    state: str = Query(default=""),
    error: str | None = Query(default=None),
    error_description: str | None = Query(default=None),
    linkedin: LinkedInDesktopService = Depends(get_linkedin_service),
) -> HTMLResponse:
    try:
        conn, denied_reason = linkedin.handle_oauth_callback(
            state=state,
            code=code,
            oauth_error=error,
            oauth_error_description=error_description,
        )
    except AppError as exc:
        return HTMLResponse(
            content=_oauth_html_page(
                success=False,
                title="LinkedIn Connection Failed",
                message=exc.message,
            ),
            status_code=exc.status_code,
        )

    if denied_reason or conn is None:
        return HTMLResponse(
            content=_oauth_html_page(
                success=False,
                title="LinkedIn Authorization Cancelled",
                message=denied_reason or "LinkedIn authorization was denied or cancelled.",
            ),
            status_code=400,
        )

    return HTMLResponse(
        content=_oauth_html_page(
            success=True,
            title=f"Connected as {conn.display_name}",
            message="Your LinkedIn account is securely connected and encrypted locally.",
        ),
        status_code=200,
    )


# ---------------------------------------------------------------------------
# Dashboard & Ollama Status
# ---------------------------------------------------------------------------


def _resolve_ai_status_payload(
    settings_svc: SettingsService, ollama_override: OllamaClient | None
) -> dict[str, object]:
    if ollama_override is not None:
        return ollama_override.check_availability()
    return settings_svc.get_embedded_ai_status()


@protected_router.get("/dashboard", response_model=DashboardSummaryRead)
def get_dashboard(
    db: Session = Depends(get_db),
    settings_svc: SettingsService = Depends(get_settings_service),
    linkedin: LinkedInDesktopService = Depends(get_linkedin_service),
    ollama_override: OllamaClient | None = Depends(get_optional_ollama_override),
) -> DashboardSummaryRead:
    ollama_info = _resolve_ai_status_payload(settings_svc, ollama_override)

    cfg = settings_svc.get_or_create_row()
    account = linkedin.get_status()

    total_published = db.scalar(
        select(func.count()).select_from(PostRecord).where(PostRecord.status == "published")
    ) or 0
    pending_drafts = db.scalar(
        select(func.count()).select_from(PostRecord).where(PostRecord.status.in_(["draft", "needs_review"]))
    ) or 0
    certs_count = db.scalar(select(func.count()).select_from(CertificateRecord)) or 0
    gh_count = db.scalar(select(func.count()).select_from(GitHubProjectRecord)) or 0
    sched_count = db.scalar(
        select(func.count()).select_from(PostRecord).where(PostRecord.status == "scheduled")
    ) or 0
    failed_posts = db.scalar(
        select(func.count()).select_from(PostRecord).where(PostRecord.status == "failed")
    ) or 0
    failed_comments = db.scalar(
        select(func.count()).select_from(CommentRecord).where(CommentRecord.status == "failed")
    ) or 0
    submitted_comments = db.scalar(
        select(func.count()).select_from(CommentRecord).where(CommentRecord.status == "submitted")
    ) or 0

    recent_posts = list(
        db.scalars(select(PostRecord).order_by(PostRecord.created_at.desc()).limit(8)).all()
    )
    recent_audit = list(
        db.scalars(select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(15)).all()
    )

    return DashboardSummaryRead(
        account=account,
        ollama=OllamaStatusRead(
            provider=str(ollama_info.get("provider", "llama.cpp")),
            configured=bool(ollama_info.get("configured")),
            available=bool(ollama_info.get("available")),
            connected=bool(ollama_info.get("connected")),
            model_available=bool(ollama_info.get("model_available")),
            model_id=ollama_info.get("model_id"),  # type: ignore[arg-type]
            base_url=ollama_info.get("base_url"),  # type: ignore[arg-type]
            installed_models=list(ollama_info.get("installed_models") or []),  # type: ignore[arg-type]
            reason=str(ollama_info.get("reason", "")),
            state=str(ollama_info.get("state", "ready" if ollama_info.get("available") else "model_missing")),
            runtime_available=bool(ollama_info.get("runtime_available", True)),
            model_installed=bool(ollama_info.get("model_installed", ollama_info.get("model_available", False))),
            model_verified=bool(ollama_info.get("model_verified", ollama_info.get("model_available", False))),
            inference_verified=bool(ollama_info.get("inference_verified", ollama_info.get("available", False))),
            gpu_mode=str(ollama_info.get("gpu_mode", "unknown")),
            last_benchmark=ollama_info.get("last_benchmark"),  # type: ignore[arg-type]
            last_error=ollama_info.get("last_error"),  # type: ignore[arg-type]
            models_dir=ollama_info.get("models_dir"),  # type: ignore[arg-type]
        ),
        automation_paused=cfg.pause_all_automation,
        onboarding_completed=bool(cfg.onboarding_completed),
        total_posts_published=int(total_published),
        pending_drafts_count=int(pending_drafts),
        certificates_processed=int(certs_count),
        github_projects_processed=int(gh_count),
        scheduled_posts_count=int(sched_count),
        failed_publications_count=int(failed_posts),
        failed_comments_count=int(failed_comments),
        comments_submitted_count=int(submitted_comments),
        recent_posts=[PostRead.model_validate(p) for p in recent_posts],
        recent_audit_events=[AuditEventRead.model_validate(e) for e in recent_audit],
    )


@protected_router.get("/ollama/status", response_model=OllamaStatusRead)
@protected_router.get("/ai/status", response_model=OllamaStatusRead)
def get_ollama_status(
    settings_svc: SettingsService = Depends(get_settings_service),
    ollama_override: OllamaClient | None = Depends(get_optional_ollama_override),
) -> OllamaStatusRead:
    info = _resolve_ai_status_payload(settings_svc, ollama_override)
    return OllamaStatusRead(
        provider=str(info.get("provider", "llama.cpp")),
        configured=bool(info.get("configured")),
        available=bool(info.get("available")),
        connected=bool(info.get("connected")),
        model_available=bool(info.get("model_available")),
        model_id=info.get("model_id"),  # type: ignore[arg-type]
        base_url=info.get("base_url"),  # type: ignore[arg-type]
        installed_models=list(info.get("installed_models") or []),  # type: ignore[arg-type]
        reason=str(info.get("reason", "")),
        state=str(info.get("state", "ready" if info.get("available") else "model_missing")),
        runtime_available=bool(info.get("runtime_available", True)),
        model_installed=bool(info.get("model_installed", info.get("model_available", False))),
        model_verified=bool(info.get("model_verified", info.get("model_available", False))),
        inference_verified=bool(info.get("inference_verified", info.get("available", False))),
        gpu_mode=str(info.get("gpu_mode", "unknown")),
        last_benchmark=info.get("last_benchmark"),  # type: ignore[arg-type]
        last_error=info.get("last_error"),  # type: ignore[arg-type]
        models_dir=info.get("models_dir"),  # type: ignore[arg-type]
    )


@protected_router.get("/ai/setup", response_model=AISetupOverviewRead)
def get_ai_setup_overview(
    settings: DesktopSettings = Depends(get_desktop_settings),
    settings_svc: SettingsService = Depends(get_settings_service),
    ollama_override: OllamaClient | None = Depends(get_optional_ollama_override),
) -> AISetupOverviewRead:
    hw = detect_hardware(settings.models_dir, resolve_llama_server_binary())
    catalog = inspect_catalog_models(settings.models_dir)
    runtime_info = _resolve_ai_status_payload(settings_svc, ollama_override)
    dl = model_download_manager.get_status()
    return AISetupOverviewRead(
        hardware=HardwareInfoRead(**hw),  # type: ignore[arg-type]
        models=[CatalogModelRead(**m) for m in catalog],  # type: ignore[arg-type]
        runtime=OllamaStatusRead(
            provider=str(runtime_info.get("provider", "llama.cpp")),
            configured=bool(runtime_info.get("configured")),
            available=bool(runtime_info.get("available")),
            connected=bool(runtime_info.get("connected")),
            model_available=bool(runtime_info.get("model_available")),
            model_id=runtime_info.get("model_id"),  # type: ignore[arg-type]
            base_url=runtime_info.get("base_url"),  # type: ignore[arg-type]
            installed_models=list(runtime_info.get("installed_models") or []),  # type: ignore[arg-type]
            reason=str(runtime_info.get("reason", "")),
            state=str(runtime_info.get("state", "model_missing")),
            runtime_available=bool(runtime_info.get("runtime_available", True)),
            model_installed=bool(runtime_info.get("model_installed", False)),
            model_verified=bool(runtime_info.get("model_verified", False)),
            inference_verified=bool(runtime_info.get("inference_verified", False)),
            gpu_mode=str(runtime_info.get("gpu_mode", "unknown")),
            last_benchmark=runtime_info.get("last_benchmark"),  # type: ignore[arg-type]
            last_error=runtime_info.get("last_error"),  # type: ignore[arg-type]
            models_dir=str(settings.models_dir),
        ),
        download=ModelDownloadStatusRead(**dl),  # type: ignore[arg-type]
    )


@protected_router.post(
    "/ai/models/download",
    response_model=ModelDownloadStatusRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_model_download(
    payload: ModelActionRequest,
    settings: DesktopSettings = Depends(get_desktop_settings),
) -> ModelDownloadStatusRead:
    def _on_ready(model_id: str) -> None:
        from handler_app.db import get_session_factory

        session_factory = get_session_factory()
        with session_factory() as bg_db:
            SettingsService(bg_db, settings).update_settings(
                AutomationSettingsUpdate(ollama_model=model_id, onboarding_completed=True)
            )

    dl = model_download_manager.start(
        model_id=payload.model_id,
        models_dir=settings.models_dir,
        on_ready_callback=_on_ready,
    )
    return ModelDownloadStatusRead(**dl)  # type: ignore[arg-type]


@protected_router.post("/ai/models/download/pause", response_model=ModelDownloadStatusRead)
def pause_model_download() -> ModelDownloadStatusRead:
    return ModelDownloadStatusRead(**model_download_manager.pause())  # type: ignore[arg-type]


@protected_router.post("/ai/models/download/cancel", response_model=ModelDownloadStatusRead)
def cancel_model_download(
    settings: DesktopSettings = Depends(get_desktop_settings),
) -> ModelDownloadStatusRead:
    return ModelDownloadStatusRead(**model_download_manager.cancel(models_dir=settings.models_dir))  # type: ignore[arg-type]


@protected_router.get("/ai/models/download/status", response_model=ModelDownloadStatusRead)
def get_model_download_status() -> ModelDownloadStatusRead:
    return ModelDownloadStatusRead(**model_download_manager.get_status())  # type: ignore[arg-type]


@protected_router.post("/ai/models/verify")
def verify_installed_model(
    payload: ModelActionRequest,
    settings: DesktopSettings = Depends(get_desktop_settings),
) -> dict[str, object]:
    spec = get_model_spec(payload.model_id)
    if spec.model_id != payload.model_id:
        raise DomainValidationError(f"Unknown model id: '{payload.model_id}'.")
    ok, note = verify_model_integrity(
        spec, settings.models_dir, force_full_hash=payload.force_full_hash
    )
    return {"model_id": spec.model_id, "verified": ok, "note": note}


@protected_router.post("/ai/models/activate", response_model=OllamaStatusRead)
def activate_installed_model(
    payload: ModelActionRequest,
    settings: DesktopSettings = Depends(get_desktop_settings),
    settings_svc: SettingsService = Depends(get_settings_service),
) -> OllamaStatusRead:
    spec = get_model_spec(payload.model_id)
    if spec.model_id != payload.model_id:
        raise DomainValidationError(f"Unknown model id: '{payload.model_id}'.")
    ok, note = verify_model_integrity(spec, settings.models_dir, force_full_hash=False)
    if not ok:
        raise DomainValidationError(note)
    llama_runtime_manager.ensure_started(
        models_dir=settings.models_dir,
        preferred_model_id=spec.model_id,
        run_startup_test=True,
    )
    settings_svc.update_settings(AutomationSettingsUpdate(ollama_model=spec.model_id))
    info = settings_svc.get_embedded_ai_status()
    return OllamaStatusRead(
        provider="llama.cpp",
        configured=bool(info.get("configured")),
        available=bool(info.get("available")),
        connected=bool(info.get("connected")),
        model_available=bool(info.get("model_available")),
        model_id=info.get("model_id"),  # type: ignore[arg-type]
        base_url=info.get("base_url"),  # type: ignore[arg-type]
        installed_models=list(info.get("installed_models") or []),  # type: ignore[arg-type]
        reason=str(info.get("reason", "")),
        state=str(info.get("state", "stopped")),
        runtime_available=bool(info.get("runtime_available", True)),
        model_installed=bool(info.get("model_installed", False)),
        model_verified=bool(info.get("model_verified", False)),
        inference_verified=bool(info.get("inference_verified", False)),
        gpu_mode=str(info.get("gpu_mode", "unknown")),
        last_benchmark=info.get("last_benchmark"),  # type: ignore[arg-type]
        last_error=info.get("last_error"),  # type: ignore[arg-type]
        models_dir=str(settings.models_dir),
    )


@protected_router.delete("/ai/models/{model_id}")
def delete_installed_model(
    model_id: str,
    settings: DesktopSettings = Depends(get_desktop_settings),
) -> dict[str, object]:
    spec = get_model_spec(model_id)
    if spec.model_id != model_id:
        raise DomainValidationError(f"Unknown model id: '{model_id}'.")
    if llama_runtime_manager.active_model_id == model_id and llama_runtime_manager.is_running():
        llama_runtime_manager.stop()
    delete_model_files(spec, settings.models_dir)
    return {"deleted": True, "model_id": model_id}


@protected_router.post("/ai/runtime/test-inference")
def run_ai_test_inference(
    settings: DesktopSettings = Depends(get_desktop_settings),
    settings_svc: SettingsService = Depends(get_settings_service),
) -> dict[str, object]:
    if not llama_runtime_manager.is_running():
        llama_runtime_manager.ensure_started(
            models_dir=settings.models_dir,
            preferred_model_id=settings_svc.resolve_preferred_gguf_id(),
            run_startup_test=False,
        )
    bench = llama_runtime_manager.run_test_inference(models_dir=settings.models_dir)
    return {"ok": True, "benchmark": bench}


@protected_router.post("/ai/runtime/start", response_model=OllamaStatusRead)
def start_ai_runtime(
    settings: DesktopSettings = Depends(get_desktop_settings),
    settings_svc: SettingsService = Depends(get_settings_service),
) -> OllamaStatusRead:
    preferred = settings_svc.resolve_preferred_gguf_id()
    llama_runtime_manager.ensure_started(
        models_dir=settings.models_dir,
        preferred_model_id=preferred,
        run_startup_test=True,
    )
    info = settings_svc.get_embedded_ai_status()
    return OllamaStatusRead(
        provider="llama.cpp",
        configured=bool(info.get("configured")),
        available=bool(info.get("available")),
        connected=bool(info.get("connected")),
        model_available=bool(info.get("model_available")),
        model_id=info.get("model_id"),  # type: ignore[arg-type]
        base_url=info.get("base_url"),  # type: ignore[arg-type]
        installed_models=list(info.get("installed_models") or []),  # type: ignore[arg-type]
        reason=str(info.get("reason", "")),
        state=str(info.get("state", "stopped")),
        runtime_available=bool(info.get("runtime_available", True)),
        model_installed=bool(info.get("model_installed", False)),
        model_verified=bool(info.get("model_verified", False)),
        inference_verified=bool(info.get("inference_verified", False)),
        gpu_mode=str(info.get("gpu_mode", "unknown")),
        last_benchmark=info.get("last_benchmark"),  # type: ignore[arg-type]
        last_error=info.get("last_error"),  # type: ignore[arg-type]
        models_dir=str(settings.models_dir),
    )


# ---------------------------------------------------------------------------
# LinkedIn Account & OAuth
# ---------------------------------------------------------------------------


@protected_router.get("/account", response_model=LinkedInAccountStatusRead)
def get_account_status(
    linkedin: LinkedInDesktopService = Depends(get_linkedin_service),
) -> LinkedInAccountStatusRead:
    return linkedin.get_status()


@protected_router.put("/account/config", response_model=LinkedInAccountStatusRead)
def update_linkedin_app_config(
    payload: LinkedInAppConfigUpdate,
    settings_svc: SettingsService = Depends(get_settings_service),
    linkedin: LinkedInDesktopService = Depends(get_linkedin_service),
) -> LinkedInAccountStatusRead:
    settings_svc.update_linkedin_app_config(
        client_id=payload.client_id,
        client_secret=payload.client_secret,
        redirect_uri=payload.redirect_uri,
    )
    return linkedin.get_status()


@protected_router.post("/linkedin/oauth/start", response_model=LinkedInOAuthStartResponse)
def start_linkedin_oauth(
    linkedin: LinkedInDesktopService = Depends(get_linkedin_service),
) -> LinkedInOAuthStartResponse:
    return linkedin.start_oauth()


@protected_router.post("/linkedin/oauth/refresh", response_model=LinkedInAccountStatusRead)
def refresh_linkedin_token(
    linkedin: LinkedInDesktopService = Depends(get_linkedin_service),
) -> LinkedInAccountStatusRead:
    return linkedin.refresh_connection()


@protected_router.post("/linkedin/disconnect", response_model=LinkedInAccountStatusRead)
def disconnect_linkedin(
    linkedin: LinkedInDesktopService = Depends(get_linkedin_service),
) -> LinkedInAccountStatusRead:
    return linkedin.disconnect()


# ---------------------------------------------------------------------------
# Certificates
# ---------------------------------------------------------------------------


@protected_router.get("/certificates", response_model=list[CertificateRead])
def list_certificates(
    svc: CertificateService = Depends(get_certificate_service),
) -> list[CertificateRead]:
    return [CertificateRead.model_validate(c) for c in svc.list_certificates()]


@protected_router.post(
    "/certificates/upload",
    response_model=CertificateProcessResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_certificate(
    file: UploadFile = File(...),
    attach_certificate_file: bool = Form(default=True),
    settings: DesktopSettings = Depends(get_desktop_settings),
    svc: CertificateService = Depends(get_certificate_service),
) -> CertificateProcessResponse:
    raw = await file.read(settings.upload_max_bytes + 1)
    return svc.process_upload(
        filename=file.filename or "certificate.pdf",
        raw_bytes=raw,
        attach_certificate_file=attach_certificate_file,
    )


@protected_router.post(
    "/certificates/{cert_id}/verify",
    response_model=CertificateProcessResponse,
)
def verify_certificate_and_generate(
    cert_id: uuid.UUID,
    payload: CertificateVerifyAndGenerateRequest,
    svc: CertificateService = Depends(get_certificate_service),
) -> CertificateProcessResponse:
    return svc.verify_and_generate(cert_id, payload)


@protected_router.get(
    "/certificates/{cert_id}/preview",
    response_model=CertificatePreviewRead,
)
def preview_certificate(
    cert_id: uuid.UUID,
    svc: CertificateService = Depends(get_certificate_service),
) -> CertificatePreviewRead:
    return svc.get_certificate_preview(cert_id)


# ---------------------------------------------------------------------------
# GitHub Projects
# ---------------------------------------------------------------------------


@protected_router.get("/github/projects", response_model=list[GitHubProjectRead])
def list_github_projects(
    svc: GitHubProjectService = Depends(get_github_service),
) -> list[GitHubProjectRead]:
    return [GitHubProjectRead.model_validate(p) for p in svc.list_projects()]


@protected_router.post(
    "/github/analyze",
    response_model=GitHubAnalyzeResponse,
    status_code=status.HTTP_201_CREATED,
)
def analyze_github_project(
    payload: GitHubAnalyzeRequest,
    svc: GitHubProjectService = Depends(get_github_service),
) -> GitHubAnalyzeResponse:
    return svc.analyze_and_prepare(payload)


@protected_router.post(
    "/github/analyze/start",
    response_model=GitHubAnalyzeJobStartResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_github_analysis_job(
    payload: GitHubAnalyzeRequest,
    db: Session = Depends(get_db),
    settings: DesktopSettings = Depends(get_desktop_settings),
    ollama_override: OllamaClient | None = Depends(get_optional_ollama_override),
    http_override: httpx.Client | None = Depends(get_optional_github_http_override),
) -> GitHubAnalyzeJobStartResponse:
    job = progress_store.create_job(payload.repo_url)
    worker_session_factory = sessionmaker(bind=db.get_bind(), autoflush=False, autocommit=False)

    def _run_job() -> None:
        worker_db = worker_session_factory()
        try:
            svc = GitHubProjectService(
                worker_db,
                settings,
                ollama_client=ollama_override,
                http_client=http_override,
            )

            def _on_progress(
                stage_key: str,
                stage_label: str | None = None,
                description: str | None = None,
                step_index: int | None = None,
            ) -> None:
                progress_store.update_stage(
                    job.job_id,
                    stage_key,
                    stage_label=stage_label,
                    description=description,
                    step_index=step_index,
                )

            result = svc.analyze_and_prepare(payload, progress_callback=_on_progress)
            progress_store.mark_completed(job.job_id, result)
        except AppError as exc:
            progress_store.mark_failed(
                job.job_id,
                code=exc.code,
                message=redact_sensitive_text(exc.message),
            )
        except Exception as exc:
            progress_store.mark_failed(
                job.job_id,
                code="github_analysis_failed",
                message=redact_sensitive_text(str(exc)) or "GitHub repository analysis failed.",
            )
        finally:
            worker_db.close()

    thread = threading.Thread(target=_run_job, daemon=True, name=f"gh-analyze-{job.job_id[:8]}")
    thread.start()
    return GitHubAnalyzeJobStartResponse(
        job_id=job.job_id,
        status=job.status,
        stage_key=job.stage_key,
        stage_label=job.stage_label,
        description=job.description,
        step_index=job.step_index,
        total_steps=job.total_steps,
    )


@protected_router.get(
    "/github/analyze/status/{job_id}",
    response_model=GitHubAnalyzeJobStatusResponse,
)
def get_github_analysis_status(job_id: str) -> GitHubAnalyzeJobStatusResponse:
    job = progress_store.get_job(job_id)
    if job is None:
        raise NotFoundError("GitHub analysis job not found.")
    return GitHubAnalyzeJobStatusResponse(
        job_id=job.job_id,
        repo_url=job.repo_url,
        status=job.status,
        stage_key=job.stage_key,
        stage_label=job.stage_label,
        description=job.description,
        step_index=job.step_index,
        total_steps=job.total_steps,
        elapsed_seconds=job.elapsed_seconds(),
        error_code=job.error_code,
        error_message=job.error_message,
        result=job.result,
    )


# ---------------------------------------------------------------------------
# LinkedIn Post Manager
# ---------------------------------------------------------------------------


@protected_router.get("/posts", response_model=list[PostRead])
def list_posts(
    status_filter: str | None = Query(default=None),
    svc: PostsService = Depends(get_posts_service),
) -> list[PostRead]:
    return [PostRead.model_validate(p) for p in svc.list_posts(status_filter=status_filter)]


@protected_router.post("/posts", response_model=PostRead, status_code=status.HTTP_201_CREATED)
def create_manual_post(
    payload: PostCreateRequest,
    svc: PostsService = Depends(get_posts_service),
) -> PostRead:
    return PostRead.model_validate(svc.create_manual_post(payload))


@protected_router.post("/posts/generate", response_model=PostRead, status_code=status.HTTP_201_CREATED)
def generate_ai_post(
    payload: PostGenerateRequest,
    svc: PostsService = Depends(get_posts_service),
) -> PostRead:
    return PostRead.model_validate(svc.generate_ai_post(payload))


@protected_router.post("/posts/format", response_model=PostFormatResponse)
def format_post_preview(payload: PostFormatRequest) -> PostFormatResponse:
    return PostFormatResponse(formatted_text=format_linkedin_post(payload.text))


@protected_router.patch("/posts/{post_id}", response_model=PostRead)
def update_post(
    post_id: uuid.UUID,
    payload: PostUpdateRequest,
    svc: PostsService = Depends(get_posts_service),
) -> PostRead:
    return PostRead.model_validate(svc.update_post(post_id, payload))


@protected_router.delete("/posts/{post_id}", status_code=status.HTTP_204_NO_CONTENT)
def discard_post(
    post_id: uuid.UUID,
    svc: PostsService = Depends(get_posts_service),
) -> Response:
    svc.discard_post(post_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@protected_router.post("/posts/{post_id}/media", response_model=PostRead)
async def attach_post_media(
    post_id: uuid.UUID,
    file: UploadFile = File(...),
    svc: PostsService = Depends(get_posts_service),
) -> PostRead:
    raw = await file.read(50 * 1024 * 1024 + 1)
    return PostRead.model_validate(
        svc.attach_media(post_id, filename=file.filename or "attachment.png", raw_bytes=raw)
    )


@protected_router.delete("/posts/{post_id}/media", response_model=PostRead)
def remove_post_media(
    post_id: uuid.UUID,
    svc: PostsService = Depends(get_posts_service),
) -> PostRead:
    return PostRead.model_validate(svc.remove_media(post_id))


@protected_router.post("/posts/{post_id}/publish", response_model=PostRead)
def publish_post(
    post_id: uuid.UUID,
    payload: PostPublishRequest,
    svc: PostsService = Depends(get_posts_service),
) -> PostRead:
    return PostRead.model_validate(svc.publish_now(post_id, payload))


@protected_router.post("/posts/{post_id}/schedule", response_model=PostRead)
def schedule_post(
    post_id: uuid.UUID,
    payload: PostScheduleRequest,
    svc: PostsService = Depends(get_posts_service),
) -> PostRead:
    return PostRead.model_validate(svc.schedule_post(post_id, payload))


@protected_router.post("/posts/{post_id}/cancel", response_model=PostRead)
def cancel_scheduled_post(
    post_id: uuid.UUID,
    svc: PostsService = Depends(get_posts_service),
) -> PostRead:
    return PostRead.model_validate(svc.cancel_schedule(post_id))


@protected_router.post("/posts/{post_id}/retry", response_model=PostRead)
def retry_failed_post(
    post_id: uuid.UUID,
    payload: PostRetryRequest | None = None,
    svc: PostsService = Depends(get_posts_service),
) -> PostRead:
    confirm_ambiguous = payload.confirm_ambiguous_retry if payload else False
    return PostRead.model_validate(
        svc.retry_failed_post(post_id, confirm_ambiguous_retry=confirm_ambiguous)
    )


# ---------------------------------------------------------------------------
# Comment Management
# ---------------------------------------------------------------------------


@protected_router.get("/comments", response_model=list[CommentRead])
def list_comments(
    svc: CommentsService = Depends(get_comments_service),
) -> list[CommentRead]:
    return [CommentRead.model_validate(c) for c in svc.list_comments()]


@protected_router.post(
    "/comments/generate",
    response_model=CommentRead,
    status_code=status.HTTP_201_CREATED,
)
def generate_comment(
    payload: CommentGenerateRequest,
    svc: CommentsService = Depends(get_comments_service),
) -> CommentRead:
    return CommentRead.model_validate(svc.generate_comment(payload))


@protected_router.post("/comments", response_model=CommentRead, status_code=status.HTTP_201_CREATED)
def create_manual_comment(
    payload: CommentCreateManualRequest,
    svc: CommentsService = Depends(get_comments_service),
) -> CommentRead:
    return CommentRead.model_validate(svc.create_manual_comment(payload))


@protected_router.patch("/comments/{comment_id}", response_model=CommentRead)
def update_comment(
    comment_id: uuid.UUID,
    payload: CommentUpdateRequest,
    svc: CommentsService = Depends(get_comments_service),
) -> CommentRead:
    return CommentRead.model_validate(svc.update_comment(comment_id, payload))


@protected_router.post("/comments/{comment_id}/publish", response_model=CommentRead)
def publish_comment(
    comment_id: uuid.UUID,
    payload: CommentPublishRequest,
    svc: CommentsService = Depends(get_comments_service),
) -> CommentRead:
    return CommentRead.model_validate(svc.publish_comment(comment_id, payload))


@protected_router.post("/comments/{comment_id}/retry", response_model=CommentRead)
def retry_comment(
    comment_id: uuid.UUID,
    svc: CommentsService = Depends(get_comments_service),
) -> CommentRead:
    return CommentRead.model_validate(svc.retry_failed_comment(comment_id))


# ---------------------------------------------------------------------------
# Settings & Audit Trail
# ---------------------------------------------------------------------------


@protected_router.get("/settings", response_model=AutomationSettingsRead)
def get_settings(
    svc: SettingsService = Depends(get_settings_service),
) -> AutomationSettingsRead:
    return svc.to_read_schema()


@protected_router.patch("/settings", response_model=AutomationSettingsRead)
def update_settings(
    payload: AutomationSettingsUpdate,
    svc: SettingsService = Depends(get_settings_service),
) -> AutomationSettingsRead:
    return svc.update_settings(payload)


@protected_router.get("/profile", response_model=PersonalBrandProfileRead)
def get_personal_brand_profile(
    svc: SettingsService = Depends(get_settings_service),
) -> PersonalBrandProfileRead:
    return svc.get_profile_read()


@protected_router.put("/profile", response_model=PersonalBrandProfileRead)
def update_personal_brand_profile(
    payload: PersonalBrandProfileUpdate,
    svc: SettingsService = Depends(get_settings_service),
) -> PersonalBrandProfileRead:
    return svc.update_profile(payload)


@protected_router.get("/audit", response_model=list[AuditEventRead])
def list_audit_events(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[AuditEventRead]:
    events = list(
        db.scalars(select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(limit)).all()
    )
    return [AuditEventRead.model_validate(e) for e in events]
