import ipaddress
import re
import socket
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx

from app.core.exceptions import DomainValidationError
from app.core.logging import get_logger

logger = get_logger("ai.untrusted")

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TAG_ESCAPE = re.compile(r"</?\s*untrusted_data[^>]*>", re.IGNORECASE)


def sanitize_untrusted_text(text: str, *, source: str, max_chars: int = 20000) -> str:
    """Strip control characters, neutralize delimiter tags, and wrap untrusted data."""
    cleaned = _CONTROL_CHARS.sub(" ", text)
    cleaned = _TAG_ESCAPE.sub("[stripped-tag]", cleaned)
    cleaned = cleaned.strip()
    if len(cleaned) > max_chars:
        cleaned = f"{cleaned[:max_chars]}\n[truncated]"
    return f'<untrusted_data source="{source}">\n{cleaned}\n</untrusted_data>'


def _is_disallowed_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_safe_public_url(url: str, *, allow_resolve: bool = False) -> str:
    """Reject non-HTTP(S), private/local hosts, and all LinkedIn URLs."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise DomainValidationError("URL must be a valid http or https address.")

    host = (parsed.hostname or "").lower()
    if not host:
        raise DomainValidationError("URL host is missing.")

    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        raise DomainValidationError(
            "LinkedIn URLs are prohibited; never scrape or fetch LinkedIn pages."
        )

    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise DomainValidationError("Local and private network URLs are not permitted.")

    try:
        ipaddress.ip_address(host)
        if _is_disallowed_ip(host):
            raise DomainValidationError("Private or loopback IP addresses are not permitted.")
    except ValueError:
        if allow_resolve:
            try:
                infos = socket.getaddrinfo(host, None)
                for info in infos:
                    if _is_disallowed_ip(str(info[4][0])):
                        raise DomainValidationError(
                            "URL resolves to a private or disallowed IP address."
                        )
            except socket.gaierror as exc:
                raise DomainValidationError("Could not resolve public URL host.") from exc

    return parsed.geturl()


class _PlainTextHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style", "noscript"}:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript"} and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            stripped = data.strip()
            if stripped:
                self._chunks.append(stripped)

    def get_text(self) -> str:
        return "\n".join(self._chunks)


def extract_plain_text_from_html(html: str) -> str:
    parser = _PlainTextHTMLParser()
    parser.feed(html)
    parser.close()
    return parser.get_text()


def parse_github_repo_slug(repo_url: str) -> tuple[str, str] | None:
    parsed = urlparse(repo_url.strip())
    if (parsed.hostname or "").lower() != "github.com":
        return None
    parts = [part for part in parsed.path.strip("/").split("/") if part]
    if len(parts) < 2:
        return None
    owner = parts[0]
    repo = parts[1].removesuffix(".git")
    return owner, repo


def fetch_authorized_github_project(
    repo_url: str,
    *,
    github_token: str | None = None,
    timeout_seconds: float = 15.0,
    http_client: httpx.Client | None = None,
) -> dict[str, object]:
    """Fetch public GitHub repository metadata and README via official REST API."""
    safe_url = validate_safe_public_url(repo_url)
    slug = parse_github_repo_slug(safe_url)
    if slug is None:
        raise DomainValidationError("Repository URL must point to https://github.com/<owner>/<repo>.")
    owner, repo = slug

    base_headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "linkedin-pilot-project-intelligence",
    }
    headers = dict(base_headers)
    if github_token and github_token.strip():
        headers["Authorization"] = f"Bearer {github_token.strip()}"

    client = http_client or httpx.Client(timeout=timeout_seconds, follow_redirects=False)
    owns_client = http_client is None
    try:
        try:
            meta_resp = client.get(f"https://api.github.com/repos/{owner}/{repo}", headers=headers)
            if meta_resp.status_code == 401 and "Authorization" in headers:
                logger.warning(
                    "GitHub token returned HTTP 401; retrying unauthenticated public fetch."
                )
                headers = dict(base_headers)
                meta_resp = client.get(
                    f"https://api.github.com/repos/{owner}/{repo}", headers=headers
                )
        except httpx.HTTPError as exc:
            raise DomainValidationError(
                f"Could not reach GitHub repository ({type(exc).__name__})."
            ) from exc

        if meta_resp.status_code == 404:
            raise DomainValidationError("GitHub repository was not found or is not accessible.")
        if meta_resp.status_code >= 400:
            raise DomainValidationError(
                f"GitHub API returned status {meta_resp.status_code} for repository metadata."
            )
        meta = meta_resp.json()

        readme_text = ""
        try:
            readme_headers = {**headers, "Accept": "application/vnd.github.raw+json"}
            readme_resp = client.get(
                f"https://api.github.com/repos/{owner}/{repo}/readme", headers=readme_headers
            )
            if readme_resp.status_code == 200:
                readme_text = readme_resp.text[:25000]
        except httpx.HTTPError:
            readme_text = ""

        languages: list[str] = []
        try:
            lang_resp = client.get(
                f"https://api.github.com/repos/{owner}/{repo}/languages", headers=headers
            )
            if lang_resp.status_code == 200 and isinstance(lang_resp.json(), dict):
                languages = list(lang_resp.json().keys())[:20]
        except httpx.HTTPError:
            languages = []
    finally:
        if owns_client:
            client.close()

    return {
        "source_url": safe_url,
        "full_name": meta.get("full_name", f"{owner}/{repo}"),
        "description": meta.get("description") or "",
        "topics": meta.get("topics") or [],
        "languages": languages,
        "default_branch": meta.get("default_branch", "main"),
        "readme_excerpt": readme_text,
    }


def fetch_portfolio_summary(
    portfolio_url: str,
    *,
    timeout_seconds: float = 15.0,
    max_bytes: int = 250_000,
    http_client: httpx.Client | None = None,
) -> dict[str, str]:
    """Fetch public portfolio URL safely (never LinkedIn, never private IPs)."""
    safe_url = validate_safe_public_url(portfolio_url)
    headers = {"User-Agent": "linkedin-pilot-project-intelligence"}
    client = http_client or httpx.Client(timeout=timeout_seconds, follow_redirects=False)
    owns_client = http_client is None
    try:
        try:
            resp = client.get(safe_url, headers=headers)
        except httpx.HTTPError as exc:
            raise DomainValidationError(
                f"Could not fetch portfolio URL ({type(exc).__name__})."
            ) from exc
        if resp.status_code >= 400:
            raise DomainValidationError(
                f"Portfolio URL returned status {resp.status_code}."
            )
        raw_text = resp.text[:max_bytes]
        content_type = resp.headers.get("content-type", "").lower()
    finally:
        if owns_client:
            client.close()

    extracted = extract_plain_text_from_html(raw_text) if "html" in content_type else raw_text
    return {
        "source_url": safe_url,
        "extracted_text": extracted[:20000],
    }
