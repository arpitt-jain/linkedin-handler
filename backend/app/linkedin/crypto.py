import base64
import binascii
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings
from app.core.exceptions import DomainValidationError, ServiceUnavailableError


def _derive_fernet_key(raw_key: str) -> bytes:
    cleaned = raw_key.strip()
    # Accept a pre-generated 44-char URL-safe base64 Fernet key directly if valid.
    try:
        decoded = base64.urlsafe_b64decode(cleaned.encode("ascii"))
        if len(decoded) == 32 and len(cleaned) == 44:
            Fernet(cleaned.encode("ascii"))
            return cleaned.encode("ascii")
    except (ValueError, binascii.Error, UnicodeEncodeError):
        pass
    digest = hashlib.sha256(cleaned.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


class TokenCipher:
    """Authenticated symmetric encryption at rest for LinkedIn OAuth tokens."""

    def __init__(self, settings: Settings) -> None:
        raw_key = (settings.linkedin_token_encryption_key or "").strip()
        if not raw_key:
            if settings.environment == "production":
                raise ServiceUnavailableError(
                    "LINKEDIN_TOKEN_ENCRYPTION_KEY must be configured in production.",
                    code="linkedin_encryption_unconfigured",
                )
            raw_key = f"linkedin-token:{settings.jwt_secret_key}"
        self._fernet = Fernet(_derive_fernet_key(raw_key))

    def encrypt(self, plaintext: str) -> str:
        if not plaintext:
            return ""
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, ciphertext: str) -> str:
        if not ciphertext:
            return ""
        try:
            return self._fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise DomainValidationError(
                "Stored LinkedIn token could not be decrypted. Reconnect your LinkedIn account."
            ) from exc


def hash_oauth_state(raw_state: str) -> str:
    return hashlib.sha256(raw_state.encode("utf-8")).hexdigest()
