"""Official LinkedIn OAuth 2.0, Documents/Images media upload, Posts API, and Comments API service."""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from handler_app.config import DesktopSettings
from handler_app.formatting import format_linkedin_post
from handler_app.models import LinkedInConnection, OAuthState, utc_now
from handler_app.pilot_reuse import (
    AuthorizationError,
    DomainValidationError,
    LinkedInActionResult,
    LinkedInAPIClient,
    LinkedInAPIError,
    PilotSettings,
    TokenCipher,
    get_logger,
    hash_oauth_state,
    redact_sensitive_text,
)
from handler_app.schemas import (
    LinkedInAccountStatusRead,
    LinkedInOAuthStartResponse,
    PermissionCapability,
)
from handler_app.security import record_audit
from handler_app.services.settings_service import SettingsService

logger = get_logger("desktop.linkedin")

DOCUMENTS_INIT_ENDPOINT = "https://api.linkedin.com/rest/documents?action=initializeUpload"
_REQUESTED_SCOPES: tuple[tuple[str, str], ...] = (
    ("openid", "OpenID Connect member identifier (sub)"),
    ("profile", "Member display name and profile picture"),
    ("email", "Primary LinkedIn account email address"),
    ("w_member_social", "Publish posts, images, documents, and authorized comments as member"),
)
_RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _mask_client_id(client_id: str | None) -> str | None:
    if not client_id:
        return None
    cleaned = client_id.strip()
    if len(cleaned) <= 6:
        return "***"
    return f"{cleaned[:4]}...{cleaned[-2:]}"


class LinkedInDesktopService:
    """Manages official LinkedIn OAuth, encrypted token storage, retries, and media/post/comment calls."""

    def __init__(
        self,
        db: Session,
        desktop_settings: DesktopSettings,
        *,
        api_client: LinkedInAPIClient | None = None,
        http_client: httpx.Client | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.db = db
        self.desktop_settings = desktop_settings
        self.settings_service = SettingsService(db, desktop_settings)
        self._explicit_api_client = api_client
        self._http_client = http_client
        self._sleep = sleep_fn

    def _pilot_settings(self) -> PilotSettings:
        return self.settings_service.resolved_pilot_settings()

    def _api_client(self) -> LinkedInAPIClient:
        if self._explicit_api_client is not None:
            return self._explicit_api_client
        return LinkedInAPIClient(self._pilot_settings(), http_client=self._http_client)

    def _cipher(self) -> TokenCipher:
        return self.desktop_settings.build_cipher()

    def get_connection(self) -> LinkedInConnection | None:
        return self.db.scalar(
            select(LinkedInConnection).where(LinkedInConnection.profile_key == "primary")
        )

    def _build_permissions(self, granted_scopes: list[str]) -> list[PermissionCapability]:
        items = [
            PermissionCapability(
                scope=scope,
                granted=(scope in granted_scopes),
                status="granted" if scope in granted_scopes else "missing",
                description=desc,
            )
            for scope, desc in _REQUESTED_SCOPES
        ]
        items.append(
            PermissionCapability(
                scope="r_member_social / r_member_social_feed",
                granted=("r_member_social" in granted_scopes or "r_member_social_feed" in granted_scopes),
                status=(
                    "granted"
                    if ("r_member_social" in granted_scopes or "r_member_social_feed" in granted_scopes)
                    else "restricted_by_linkedin"
                ),
                description=(
                    "Reading external LinkedIn posts/feeds is restricted by LinkedIn to vetted "
                    "Community Management API partners. Manual URL + context input is used safely."
                ),
            )
        )
        return items

    def get_status(self) -> LinkedInAccountStatusRead:
        pilot = self._pilot_settings()
        conn = self.get_connection()
        redirect_uri = pilot.linkedin_redirect_uri or self.desktop_settings.resolved_redirect_uri
        preview = _mask_client_id(pilot.linkedin_client_id)

        if conn is None or conn.status == "disconnected":
            return LinkedInAccountStatusRead(
                oauth_configured=pilot.linkedin_is_configured,
                client_id_preview=preview,
                redirect_uri=redirect_uri,
                connected=False,
                status="disconnected" if conn else ("not_connected" if pilot.linkedin_is_configured else "not_configured"),
                permissions=self._build_permissions([]),
                reason=(
                    "LinkedIn Developer App credentials are not configured yet."
                    if not pilot.linkedin_is_configured
                    else "No LinkedIn account is currently connected."
                ),
            )

        now = utc_now()
        exp = _as_utc(conn.token_expires_at)
        is_expired = bool(exp is not None and exp <= now)
        if is_expired and conn.status == "connected":
            conn.status = "expired"
            conn.last_error = "LinkedIn access token expired. Reconnect or refresh your account."
            self.db.commit()
            self.db.refresh(conn)

        scopes = list(conn.granted_scopes or [])
        missing = [scope for scope, _ in _REQUESTED_SCOPES if scope not in scopes]
        effective_connected = (
            conn.status == "connected" and not is_expired and bool(conn.encrypted_access_token)
        )
        can_social = effective_connected and "w_member_social" in scopes

        if not effective_connected:
            reason = conn.last_error or "LinkedIn session is inactive or expired. Reconnect your account."
        elif "w_member_social" not in scopes:
            reason = "Connected to LinkedIn, but 'w_member_social' scope was not granted."
        else:
            reason = "Connected to LinkedIn and authorized for publishing."

        return LinkedInAccountStatusRead(
            oauth_configured=pilot.linkedin_is_configured,
            client_id_preview=preview,
            redirect_uri=redirect_uri,
            connected=effective_connected,
            status=conn.status,
            member_sub=conn.member_sub or None,
            person_urn=conn.person_urn or None,
            display_name=conn.display_name or None,
            email=conn.email or None,
            profile_picture_url=conn.profile_picture_url or None,
            granted_scopes=scopes,
            missing_permissions=missing,
            permissions=self._build_permissions(scopes),
            can_publish=can_social,
            can_comment=can_social,
            supports_refresh=conn.supports_refresh,
            token_expires_at=conn.token_expires_at,
            token_expired=is_expired,
            connected_at=conn.connected_at,
            last_error=conn.last_error,
            reason=reason,
        )

    def start_oauth(self) -> LinkedInOAuthStartResponse:
        pilot = self._pilot_settings()
        if not pilot.linkedin_is_configured:
            raise DomainValidationError(
                "Configure LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET in Account Settings or .env first."
            )
        raw_state = secrets.token_urlsafe(32)
        state_row = OAuthState(
            state_hash=hash_oauth_state(raw_state),
            expires_at=utc_now() + timedelta(minutes=10),
        )
        self.db.add(state_row)
        record_audit(
            self.db,
            action="linkedin.oauth.started",
            resource_type="linkedin_connection",
            resource_id="primary",
            status_label="info",
        )
        self.db.commit()
        auth_url = self._api_client().build_authorization_url(state=raw_state)
        return LinkedInOAuthStartResponse(authorization_url=auth_url, expires_in_seconds=600)

    def handle_oauth_callback(
        self,
        *,
        state: str,
        code: str | None,
        oauth_error: str | None = None,
        oauth_error_description: str | None = None,
    ) -> tuple[LinkedInConnection | None, str | None]:
        if not state:
            raise AuthorizationError("Missing OAuth state parameter.")

        state_row = self.db.scalar(
            select(OAuthState).where(OAuthState.state_hash == hash_oauth_state(state))
        )
        if state_row is None or state_row.used_at is not None:
            raise AuthorizationError("Invalid or already-used OAuth state (CSRF protection).")

        exp = _as_utc(state_row.expires_at)
        if exp is None or exp <= utc_now():
            raise AuthorizationError("OAuth state expired. Restart the LinkedIn connection from the app.")

        state_row.used_at = utc_now()

        if oauth_error:
            safe_reason = redact_sensitive_text(oauth_error_description or oauth_error)[:240]
            conn = self.get_connection()
            if conn is not None:
                conn.last_error = safe_reason
            record_audit(
                self.db,
                action="linkedin.oauth.denied",
                resource_type="linkedin_connection",
                resource_id="primary",
                status_label="error",
                details={"reason": safe_reason},
            )
            self.db.commit()
            return None, safe_reason

        if not code:
            self.db.commit()
            raise DomainValidationError("Missing LinkedIn authorization code.")

        api_client = self._api_client()
        token_res = api_client.exchange_code_for_token(code=code)
        userinfo = api_client.fetch_userinfo(access_token=token_res.access_token)

        cipher = self._cipher()
        now = utc_now()
        token_exp = now + timedelta(seconds=token_res.expires_in)
        refresh_exp = (
            now + timedelta(seconds=token_res.refresh_token_expires_in)
            if token_res.refresh_token and token_res.refresh_token_expires_in
            else None
        )

        conn = self.get_connection()
        if conn is None:
            conn = LinkedInConnection(profile_key="primary")
            self.db.add(conn)

        conn.member_sub = userinfo.sub
        conn.person_urn = userinfo.person_urn
        conn.display_name = userinfo.name
        conn.email = userinfo.email
        conn.profile_picture_url = userinfo.picture
        conn.encrypted_access_token = cipher.encrypt(token_res.access_token)
        conn.encrypted_refresh_token = (
            cipher.encrypt(token_res.refresh_token) if token_res.refresh_token else None
        )
        conn.token_expires_at = token_exp
        conn.refresh_token_expires_at = refresh_exp
        conn.supports_refresh = bool(token_res.refresh_token)
        conn.granted_scopes = token_res.scopes
        conn.status = "connected"
        conn.last_error = None
        conn.connected_at = now
        conn.disconnected_at = None

        record_audit(
            self.db,
            action="linkedin.oauth.connected",
            resource_type="linkedin_connection",
            resource_id="primary",
            status_label="success",
            details={
                "display_name": userinfo.name,
                "granted_scopes": token_res.scopes,
                "supports_refresh": conn.supports_refresh,
            },
        )
        self.db.commit()
        self.db.refresh(conn)
        return conn, None

    def refresh_connection(self) -> LinkedInAccountStatusRead:
        conn = self.get_connection()
        if conn is None or conn.status == "disconnected":
            raise DomainValidationError("LinkedIn account is not connected.")
        if not conn.supports_refresh or not conn.encrypted_refresh_token:
            raise DomainValidationError(
                "This LinkedIn OAuth grant does not include a refresh token. Reconnect when expired."
            )
        cipher = self._cipher()
        raw_refresh = cipher.decrypt(conn.encrypted_refresh_token)
        refreshed = self._api_client().refresh_access_token(refresh_token=raw_refresh)
        now = utc_now()
        conn.encrypted_access_token = cipher.encrypt(refreshed.access_token)
        if refreshed.refresh_token:
            conn.encrypted_refresh_token = cipher.encrypt(refreshed.refresh_token)
        conn.token_expires_at = now + timedelta(seconds=refreshed.expires_in)
        if refreshed.refresh_token_expires_in:
            conn.refresh_token_expires_at = now + timedelta(
                seconds=refreshed.refresh_token_expires_in
            )
        if refreshed.scopes:
            conn.granted_scopes = refreshed.scopes
        conn.status = "connected"
        conn.last_error = None

        record_audit(
            self.db,
            action="linkedin.oauth.refreshed",
            resource_type="linkedin_connection",
            resource_id="primary",
            status_label="success",
        )
        self.db.commit()
        return self.get_status()

    def disconnect(self) -> LinkedInAccountStatusRead:
        conn = self.get_connection()
        if conn is not None:
            conn.encrypted_access_token = ""
            conn.encrypted_refresh_token = None
            conn.token_expires_at = None
            conn.refresh_token_expires_at = None
            conn.supports_refresh = False
            conn.granted_scopes = []
            conn.status = "disconnected"
            conn.last_error = None
            conn.disconnected_at = utc_now()
            record_audit(
                self.db,
                action="linkedin.oauth.disconnected",
                resource_type="linkedin_connection",
                resource_id="primary",
                status_label="info",
            )
            self.db.commit()
        return self.get_status()

    def require_social_credentials(self) -> tuple[LinkedInConnection, str]:
        conn = self.get_connection()
        if conn is None or conn.status != "connected" or not conn.encrypted_access_token:
            raise DomainValidationError(
                "Connect an active LinkedIn account on the Account page before publishing."
            )
        exp = _as_utc(conn.token_expires_at)
        if exp is not None and exp <= utc_now():
            conn.status = "expired"
            conn.last_error = "LinkedIn access token expired. Reconnect your account."
            self.db.commit()
            raise DomainValidationError(
                "LinkedIn access token has expired. Reconnect your account on the Account page."
            )
        scopes = list(conn.granted_scopes or [])
        if "w_member_social" not in scopes:
            raise AuthorizationError(
                "Connected LinkedIn account lacks 'w_member_social' permission."
            )
        if not conn.person_urn:
            raise DomainValidationError("LinkedIn person URN is missing. Reconnect your account.")
        access_token = self._cipher().decrypt(conn.encrypted_access_token)
        return conn, access_token

    def _run_with_retry(self, fn: Callable[[], object]) -> object:
        max_attempts = 3
        last_exc: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                return fn()
            except LinkedInAPIError as exc:
                last_exc = exc
                if exc.api_status in _RETRYABLE_STATUSES and attempt < max_attempts:
                    logger.warning(
                        "Retryable LinkedIn API status %s on attempt %d/%d",
                        exc.api_status,
                        attempt,
                        max_attempts,
                    )
                    self._sleep(0.75 * (2 ** (attempt - 1)))
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    def upload_document(
        self,
        *,
        access_token: str,
        owner_urn: str,
        document_bytes: bytes,
        content_type: str = "application/pdf",
    ) -> str:
        if not document_bytes or len(document_bytes) > 50 * 1024 * 1024:
            raise DomainValidationError("LinkedIn PDF document must be non-empty and <= 50 MB.")
        pilot = self._pilot_settings()
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Linkedin-Version": pilot.linkedin_api_version,
            "X-Restli-Protocol-Version": "2.0.0",
            "Content-Type": "application/json",
        }
        api_http = self._api_client()._http_client
        shared_http = self._http_client or api_http
        client = shared_http or httpx.Client(timeout=pilot.linkedin_request_timeout_seconds)
        owns = shared_http is None
        try:
            try:
                init_resp = client.post(
                    DOCUMENTS_INIT_ENDPOINT,
                    json={"initializeUploadRequest": {"owner": owner_urn}},
                    headers=headers,
                )
            except httpx.HTTPError as exc:
                raise LinkedInAPIError(
                    f"Could not reach LinkedIn Documents API ({type(exc).__name__}).",
                    status_code=503,
                    api_status=503,
                    code="linkedin_unreachable",
                ) from exc

            if init_resp.status_code == 401:
                raise LinkedInAPIError(
                    "LinkedIn access token is expired or revoked while initializing document upload.",
                    status_code=401,
                    api_status=401,
                    code="linkedin_token_expired",
                    mark_expired=True,
                )
            if init_resp.status_code >= 400:
                raise LinkedInAPIError(
                    f"LinkedIn Documents API rejected upload initialization ({init_resp.status_code}).",
                    status_code=422 if init_resp.status_code < 500 else 503,
                    api_status=init_resp.status_code,
                    code="linkedin_document_init_failed",
                )

            init_val = init_resp.json().get("value") or {}
            upload_url = str(init_val.get("uploadUrl") or "")
            document_urn = str(init_val.get("document") or "")
            if not upload_url or not document_urn:
                raise LinkedInAPIError("LinkedIn Documents API did not return uploadUrl and document URN.")

            try:
                put_resp = client.put(
                    upload_url,
                    content=document_bytes,
                    headers={"Content-Type": content_type},
                )
            except httpx.HTTPError as exc:
                raise LinkedInAPIError(
                    f"Failed uploading document binary to LinkedIn ({type(exc).__name__}).",
                    status_code=503,
                    api_status=503,
                    code="linkedin_unreachable",
                ) from exc

            if put_resp.status_code >= 400:
                raise LinkedInAPIError(
                    f"LinkedIn document binary upload failed ({put_resp.status_code}).",
                    status_code=502,
                    api_status=put_resp.status_code,
                    code="linkedin_document_upload_failed",
                )
            return document_urn
        finally:
            if owns:
                client.close()

    def upload_media_file(
        self,
        *,
        access_token: str,
        owner_urn: str,
        media_path: str,
        media_kind: str,
        content_type: str,
    ) -> str:
        raw_bytes = Path(media_path).read_bytes()
        if media_kind == "document":
            urn = self._run_with_retry(
                lambda: self.upload_document(
                    access_token=access_token,
                    owner_urn=owner_urn,
                    document_bytes=raw_bytes,
                    content_type=content_type,
                )
            )
            return str(urn)

        api_client = self._api_client()
        urn = self._run_with_retry(
            lambda: api_client.upload_image(
                access_token=access_token,
                owner_urn=owner_urn,
                image_bytes=raw_bytes,
                content_type=content_type,
            )
        )
        return str(urn)

    def publish_post(
        self,
        *,
        commentary: str,
        media_path: str | None = None,
        media_kind: str | None = None,
        media_content_type: str | None = None,
        media_title: str | None = None,
        existing_media_urn: str | None = None,
    ) -> tuple[LinkedInActionResult, str | None]:
        conn, access_token = self.require_social_credentials()
        media_urn = existing_media_urn
        try:
            if not media_urn and media_path and media_kind and media_content_type:
                if Path(media_path).is_file():
                    media_urn = self.upload_media_file(
                        access_token=access_token,
                        owner_urn=conn.person_urn,
                        media_path=media_path,
                        media_kind=media_kind,
                        content_type=media_content_type,
                    )

            api_client = self._api_client()
            clean_commentary = format_linkedin_post(commentary)
            resolved_title = (media_title or "Attachment")[:200] if media_urn else None
            # Mutating POST /rest/posts is NOT auto-retried on 5xx/timeout to avoid duplicate posts.
            res = api_client.create_post(
                access_token=access_token,
                author_urn=conn.person_urn,
                commentary=clean_commentary,
                image_urn=media_urn,
                image_title=resolved_title,
            )
            if not res.urn:
                raise LinkedInAPIError(
                    "LinkedIn returned HTTP 2xx without a confirmed post identifier (x-restli-id).",
                    status_code=502,
                    api_status=res.api_status,
                    code="linkedin_missing_post_urn",
                )
            return res, media_urn
        except LinkedInAPIError as exc:
            if exc.mark_expired:
                conn.status = "expired"
                conn.last_error = redact_sensitive_text(exc.message)
                self.db.commit()
            raise

    def submit_comment(
        self,
        *,
        target_post_urn: str,
        comment_text: str,
    ) -> LinkedInActionResult:
        conn, access_token = self.require_social_credentials()
        api_client = self._api_client()
        try:
            # Mutating comment submission is not blindly retried on ambiguous 5xx/timeout.
            res = api_client.create_comment(
                access_token=access_token,
                actor_urn=conn.person_urn,
                target_post_urn=target_post_urn,
                comment_text=format_linkedin_post(comment_text),
            )
            return res
        except LinkedInAPIError as exc:
            if exc.mark_expired:
                conn.status = "expired"
                conn.last_error = redact_sensitive_text(exc.message)
                self.db.commit()
            raise
