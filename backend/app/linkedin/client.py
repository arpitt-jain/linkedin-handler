import re
from dataclasses import dataclass
from urllib.parse import quote, urlencode, urlparse

import httpx

from app.core.config import Settings
from app.core.exceptions import AppError, DomainValidationError
from app.core.logging import get_logger

logger = get_logger("linkedin.client")

AUTHORIZATION_ENDPOINT = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN_ENDPOINT = "https://www.linkedin.com/oauth/v2/accessToken"  # noqa: S105
USERINFO_ENDPOINT = "https://api.linkedin.com/v2/userinfo"
POSTS_ENDPOINT = "https://api.linkedin.com/rest/posts"
IMAGES_INIT_ENDPOINT = "https://api.linkedin.com/rest/images?action=initializeUpload"
SOCIAL_COMMENTS_URL = "https://api.linkedin.com/rest/socialActions/{target_urn}/comments"

_URN_PATTERN = re.compile(r"(urn:li:(?:ugcPost|share|activity):\d+)")
_ACTIVITY_SLUG_PATTERN = re.compile(r"(?:^|[-/])activity-(\d+)(?:[-/?#]|$)")
_ALLOWED_IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})
_MAX_IMAGE_BYTES = 5 * 1024 * 1024


class LinkedInAPIError(AppError):
    """Structured error raised when an official LinkedIn API request fails."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 502,
        api_status: int = 502,
        code: str = "linkedin_api_error",
        mark_expired: bool = False,
    ) -> None:
        super().__init__(message, status_code=status_code, code=code)
        self.api_status = api_status
        self.mark_expired = mark_expired


@dataclass(slots=True)
class LinkedInTokenResult:
    access_token: str
    expires_in: int
    scopes: list[str]
    refresh_token: str | None = None
    refresh_token_expires_in: int | None = None


@dataclass(slots=True)
class LinkedInUserInfo:
    sub: str
    person_urn: str
    name: str
    email: str
    picture: str


@dataclass(slots=True)
class LinkedInActionResult:
    urn: str | None
    api_status: int


def parse_scope_string(raw_scope: str) -> list[str]:
    if not raw_scope:
        return []
    parts = re.split(r"[\s,]+", raw_scope.strip())
    seen: list[str] = []
    for item in parts:
        cleaned = item.strip()
        if cleaned and cleaned not in seen:
            seen.append(cleaned)
    return seen


def extract_post_urn_from_url_or_urn(value: str) -> str:
    """Validate and extract a LinkedIn post URN from a post URL or explicit URN."""
    cleaned = value.strip()
    if not cleaned:
        raise DomainValidationError("A LinkedIn post URL or URN is required.")

    direct_match = _URN_PATTERN.fullmatch(cleaned)
    if direct_match:
        return direct_match.group(1)

    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not (
        host == "linkedin.com" or host.endswith(".linkedin.com")
    ):
        raise DomainValidationError(
            "Provide a valid https://www.linkedin.com post URL or direct LinkedIn URN "
            "(urn:li:share:..., urn:li:ugcPost:..., or urn:li:activity:...)."
        )

    urn_in_url = _URN_PATTERN.search(cleaned)
    if urn_in_url:
        return urn_in_url.group(1)

    slug_match = _ACTIVITY_SLUG_PATTERN.search(parsed.path)
    if slug_match:
        return f"urn:li:activity:{slug_match.group(1)}"

    raise DomainValidationError(
        "Could not find a LinkedIn post identifier in that URL. Paste the full post URL "
        "containing the activity/ugcPost/share ID, or enter the post URN directly."
    )


def _extract_safe_error_message(resp: httpx.Response) -> str:
    try:
        payload = resp.json()
        if isinstance(payload, dict):
            msg = payload.get("message") or payload.get("error_description") or payload.get("error")
            if msg:
                return str(msg)[:280]
    except ValueError:
        pass
    return f"LinkedIn API returned HTTP {resp.status_code}."


def _build_linkedin_error(resp: httpx.Response, *, action: str) -> LinkedInAPIError:
    detail = _extract_safe_error_message(resp)
    status = resp.status_code
    if status == 401:
        return LinkedInAPIError(
            f"LinkedIn access token is expired or revoked while attempting to {action}. "
            "Reconnect your LinkedIn account.",
            status_code=401,
            api_status=401,
            code="linkedin_token_expired",
            mark_expired=True,
        )
    if status == 403:
        return LinkedInAPIError(
            f"LinkedIn denied permission to {action} ({detail}). "
            "Verify the granted w_member_social permission on your LinkedIn app.",
            status_code=403,
            api_status=403,
            code="linkedin_insufficient_permissions",
        )
    if status == 404:
        return LinkedInAPIError(
            f"LinkedIn target resource was not found for {action}.",
            status_code=404,
            api_status=404,
            code="linkedin_target_not_found",
        )
    if status == 429:
        return LinkedInAPIError(
            f"LinkedIn API rate limit reached while attempting to {action}. Retry later.",
            status_code=429,
            api_status=429,
            code="linkedin_rate_limited",
        )
    if status >= 500:
        return LinkedInAPIError(
            f"LinkedIn API upstream error ({status}) while attempting to {action}.",
            status_code=503,
            api_status=status,
            code="linkedin_upstream_error",
        )
    return LinkedInAPIError(
        f"LinkedIn rejected {action} ({status}): {detail}",
        status_code=422,
        api_status=status,
        code="linkedin_request_rejected",
    )


class LinkedInAPIClient:
    """Official LinkedIn OAuth 2.0, OIDC UserInfo, Posts API, Images API, and Comments client."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings
        self._http_client = http_client

    def _rest_headers(self, access_token: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {access_token}",
            "Linkedin-Version": self.settings.linkedin_api_version,
            "X-Restli-Protocol-Version": "2.0.0",
            "Content-Type": "application/json",
        }

    def build_authorization_url(self, *, state: str) -> str:
        if not self.settings.linkedin_is_configured:
            raise LinkedInAPIError(
                "LinkedIn OAuth is not configured on the backend.",
                status_code=503,
                api_status=503,
                code="linkedin_not_configured",
            )
        query = urlencode(
            {
                "response_type": "code",
                "client_id": self.settings.linkedin_client_id,
                "redirect_uri": self.settings.linkedin_redirect_uri,
                "state": state,
                "scope": self.settings.linkedin_oauth_scopes,
            }
        )
        return f"{AUTHORIZATION_ENDPOINT}?{query}"

    def exchange_code_for_token(self, *, code: str) -> LinkedInTokenResult:
        if not self.settings.linkedin_is_configured:
            raise LinkedInAPIError(
                "LinkedIn OAuth is not configured on the backend.",
                status_code=503,
                api_status=503,
                code="linkedin_not_configured",
            )
        client = self._http_client or httpx.Client(
            timeout=self.settings.linkedin_request_timeout_seconds
        )
        owns = self._http_client is None
        try:
            try:
                resp = client.post(
                    TOKEN_ENDPOINT,
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "redirect_uri": self.settings.linkedin_redirect_uri,
                        "client_id": self.settings.linkedin_client_id,
                        "client_secret": self.settings.linkedin_client_secret,
                    },
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
            except httpx.HTTPError as exc:
                raise LinkedInAPIError(
                    f"Could not reach LinkedIn token endpoint ({type(exc).__name__}).",
                    status_code=503,
                    api_status=503,
                    code="linkedin_unreachable",
                ) from exc
        finally:
            if owns:
                client.close()

        if resp.status_code >= 400:
            raise _build_linkedin_error(resp, action="exchange OAuth authorization code")

        data = resp.json()
        access_token = str(data.get("access_token") or "")
        if not access_token:
            raise LinkedInAPIError(
                "LinkedIn token response did not include an access_token.",
                status_code=502,
                api_status=resp.status_code,
            )
        raw_refresh = data.get("refresh_token")
        raw_refresh_exp = data.get("refresh_token_expires_in")
        return LinkedInTokenResult(
            access_token=access_token,
            expires_in=int(data.get("expires_in") or 5184000),
            scopes=parse_scope_string(str(data.get("scope") or "")),
            refresh_token=str(raw_refresh) if raw_refresh else None,
            refresh_token_expires_in=int(raw_refresh_exp) if raw_refresh_exp else None,
        )

    def refresh_access_token(self, *, refresh_token: str) -> LinkedInTokenResult:
        if not self.settings.linkedin_is_configured:
            raise LinkedInAPIError(
                "LinkedIn OAuth is not configured on the backend.",
                status_code=503,
                api_status=503,
                code="linkedin_not_configured",
            )
        client = self._http_client or httpx.Client(
            timeout=self.settings.linkedin_request_timeout_seconds
        )
        owns = self._http_client is None
        try:
            try:
                resp = client.post(
                    TOKEN_ENDPOINT,
                    data={
                        "grant_type": "refresh_token",
                        "refresh_token": refresh_token,
                        "client_id": self.settings.linkedin_client_id,
                        "client_secret": self.settings.linkedin_client_secret,
                    },
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
            except httpx.HTTPError as exc:
                raise LinkedInAPIError(
                    f"Could not reach LinkedIn token refresh endpoint ({type(exc).__name__}).",
                    status_code=503,
                    api_status=503,
                    code="linkedin_unreachable",
                ) from exc
        finally:
            if owns:
                client.close()

        if resp.status_code >= 400:
            raise _build_linkedin_error(resp, action="refresh LinkedIn token")

        data = resp.json()
        access_token = str(data.get("access_token") or "")
        if not access_token:
            raise LinkedInAPIError("LinkedIn token refresh returned no access_token.")
        raw_refresh = data.get("refresh_token") or refresh_token
        raw_refresh_exp = data.get("refresh_token_expires_in")
        return LinkedInTokenResult(
            access_token=access_token,
            expires_in=int(data.get("expires_in") or 5184000),
            scopes=parse_scope_string(str(data.get("scope") or "")),
            refresh_token=str(raw_refresh) if raw_refresh else None,
            refresh_token_expires_in=int(raw_refresh_exp) if raw_refresh_exp else None,
        )

    def fetch_userinfo(self, *, access_token: str) -> LinkedInUserInfo:
        client = self._http_client or httpx.Client(
            timeout=self.settings.linkedin_request_timeout_seconds
        )
        owns = self._http_client is None
        try:
            try:
                resp = client.get(
                    USERINFO_ENDPOINT,
                    headers={"Authorization": f"Bearer {access_token}"},
                )
            except httpx.HTTPError as exc:
                raise LinkedInAPIError(
                    f"Could not reach LinkedIn UserInfo endpoint ({type(exc).__name__}).",
                    status_code=503,
                    api_status=503,
                    code="linkedin_unreachable",
                ) from exc
        finally:
            if owns:
                client.close()

        if resp.status_code >= 400:
            raise _build_linkedin_error(resp, action="fetch LinkedIn profile identity")

        data = resp.json()
        sub = str(data.get("sub") or "").strip()
        if not sub:
            raise LinkedInAPIError("LinkedIn UserInfo response is missing the member 'sub' ID.")
        person_urn = sub if sub.startswith("urn:li:person:") else f"urn:li:person:{sub}"
        name = str(
            data.get("name")
            or f"{data.get('given_name', '')} {data.get('family_name', '')}".strip()
            or "LinkedIn Member"
        )
        return LinkedInUserInfo(
            sub=sub,
            person_urn=person_urn,
            name=name,
            email=str(data.get("email") or ""),
            picture=str(data.get("picture") or ""),
        )

    def upload_image(
        self,
        *,
        access_token: str,
        owner_urn: str,
        image_bytes: bytes,
        content_type: str,
    ) -> str:
        if content_type.lower() not in _ALLOWED_IMAGE_TYPES:
            raise DomainValidationError(
                "Only PNG, JPEG, WebP, or GIF images are supported for LinkedIn posts."
            )
        if not image_bytes or len(image_bytes) > _MAX_IMAGE_BYTES:
            raise DomainValidationError("LinkedIn image must be non-empty and at most 5 MB.")

        client = self._http_client or httpx.Client(
            timeout=self.settings.linkedin_request_timeout_seconds
        )
        owns = self._http_client is None
        try:
            try:
                init_resp = client.post(
                    IMAGES_INIT_ENDPOINT,
                    json={"initializeUploadRequest": {"owner": owner_urn}},
                    headers=self._rest_headers(access_token),
                )
            except httpx.HTTPError as exc:
                raise LinkedInAPIError(
                    f"Could not reach LinkedIn Images API ({type(exc).__name__}).",
                    status_code=503,
                    api_status=503,
                    code="linkedin_unreachable",
                ) from exc

            if init_resp.status_code >= 400:
                raise _build_linkedin_error(init_resp, action="initialize LinkedIn image upload")

            init_data = init_resp.json().get("value") or {}
            upload_url = str(init_data.get("uploadUrl") or "")
            image_urn = str(init_data.get("image") or "")
            if not upload_url or not image_urn:
                raise LinkedInAPIError(
                    "LinkedIn Images API did not return uploadUrl and image URN."
                )

            try:
                put_resp = client.put(
                    upload_url,
                    content=image_bytes,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": content_type,
                    },
                )
            except httpx.HTTPError as exc:
                raise LinkedInAPIError(
                    f"Failed uploading image binary to LinkedIn ({type(exc).__name__}).",
                    status_code=503,
                    api_status=503,
                    code="linkedin_unreachable",
                ) from exc

            if put_resp.status_code >= 400:
                raise _build_linkedin_error(put_resp, action="upload LinkedIn image binary")
            return image_urn
        finally:
            if owns:
                client.close()

    def create_post(
        self,
        *,
        access_token: str,
        author_urn: str,
        commentary: str,
        image_urn: str | None = None,
        image_title: str | None = None,
    ) -> LinkedInActionResult:
        payload: dict[str, object] = {
            "author": author_urn,
            "commentary": commentary,
            "visibility": "PUBLIC",
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": [],
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        if image_urn:
            media_obj: dict[str, str] = {"id": image_urn}
            if image_title:
                media_obj["title"] = image_title[:200]
            payload["content"] = {"media": media_obj}

        client = self._http_client or httpx.Client(
            timeout=self.settings.linkedin_request_timeout_seconds
        )
        owns = self._http_client is None
        try:
            try:
                resp = client.post(
                    POSTS_ENDPOINT,
                    json=payload,
                    headers=self._rest_headers(access_token),
                )
            except httpx.HTTPError as exc:
                raise LinkedInAPIError(
                    f"Could not reach LinkedIn Posts API ({type(exc).__name__}).",
                    status_code=503,
                    api_status=503,
                    code="linkedin_unreachable",
                ) from exc
        finally:
            if owns:
                client.close()

        if resp.status_code >= 400:
            raise _build_linkedin_error(resp, action="publish LinkedIn post")

        post_urn = resp.headers.get("x-restli-id") or resp.headers.get("X-RestLi-Id")
        logger.info("Published LinkedIn post (HTTP %d)", resp.status_code)
        return LinkedInActionResult(urn=post_urn, api_status=resp.status_code)

    def create_comment(
        self,
        *,
        access_token: str,
        actor_urn: str,
        target_post_urn: str,
        comment_text: str,
    ) -> LinkedInActionResult:
        encoded_urn = quote(target_post_urn, safe="")
        url = SOCIAL_COMMENTS_URL.format(target_urn=encoded_urn)
        payload = {
            "actor": actor_urn,
            "object": target_post_urn,
            "message": {"text": comment_text},
        }
        client = self._http_client or httpx.Client(
            timeout=self.settings.linkedin_request_timeout_seconds
        )
        owns = self._http_client is None
        try:
            try:
                resp = client.post(
                    url,
                    json=payload,
                    headers=self._rest_headers(access_token),
                )
            except httpx.HTTPError as exc:
                raise LinkedInAPIError(
                    f"Could not reach LinkedIn Comments API ({type(exc).__name__}).",
                    status_code=503,
                    api_status=503,
                    code="linkedin_unreachable",
                ) from exc
        finally:
            if owns:
                client.close()

        if resp.status_code >= 400:
            raise _build_linkedin_error(resp, action="submit LinkedIn comment")

        comment_urn = resp.headers.get("x-restli-id") or resp.headers.get("X-RestLi-Id")
        if not comment_urn:
            try:
                comment_urn = resp.json().get("id")
            except ValueError:
                comment_urn = None
        logger.info("Submitted LinkedIn comment (HTTP %d)", resp.status_code)
        return LinkedInActionResult(urn=comment_urn, api_status=resp.status_code)
