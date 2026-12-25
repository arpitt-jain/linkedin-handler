import hashlib
import hmac
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from redis import Redis
from redis.exceptions import RedisError

from app.core.config import Settings
from app.core.exceptions import AuthenticationError, RateLimitError

_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    type=Type.ID,
)


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _HASHER.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return _HASHER.verify(hashed_password, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def hash_token(raw_token: str) -> str:
    """Compute SHA-256 digest of a refresh token before database storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(
    user_id: uuid.UUID,
    email: str,
    settings: Settings,
) -> tuple[str, str, datetime]:
    """Create a signed JWT access token."""
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.access_token_expire_minutes)
    jti = str(uuid.uuid4())
    payload = {
        "sub": str(user_id),
        "email": email,
        "type": "access",
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, jti, expires_at


def create_refresh_token(
    user_id: uuid.UUID,
    family_id: uuid.UUID,
    settings: Settings,
) -> tuple[str, str, datetime]:
    """Create a signed JWT refresh token bound to a rotation family."""
    now = datetime.now(UTC)
    expires_at = now + timedelta(days=settings.refresh_token_expire_days)
    jti = str(uuid.uuid4())
    payload = {
        "sub": str(user_id),
        "family_id": str(family_id),
        "type": "refresh",
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, jti, expires_at


def decode_token(
    token: str,
    expected_type: Literal["access", "refresh"],
    settings: Settings,
) -> dict[str, Any]:
    """Validate and decode a JWT token, enforcing token type."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "iat", "jti", "type"]},
        )
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid or expired authentication token.") from exc

    if payload.get("type") != expected_type:
        raise AuthenticationError("Invalid token type.")
    return payload


def generate_csrf_token() -> str:
    """Generate a cryptographically random CSRF token."""
    return secrets.token_urlsafe(32)


def verify_csrf_token(cookie_token: str | None, header_token: str | None) -> bool:
    """Verify double-submit CSRF cookie and header match using constant-time comparison."""
    if not cookie_token or not header_token:
        return False
    return hmac.compare_digest(cookie_token, header_token)


class RateLimiter:
    """Sliding/window rate limiter backed by Redis with thread-safe in-memory fallback."""

    def __init__(self, redis_url: str | None = None) -> None:
        self._redis_url = redis_url
        self._lock = threading.Lock()
        self._memory_buckets: dict[str, deque[float]] = defaultdict(deque)

    def _check_redis(self, key: str, limit: int, window_seconds: int) -> bool | None:
        if not self._redis_url:
            return None
        try:
            client = Redis.from_url(self._redis_url, socket_connect_timeout=0.5, socket_timeout=0.5)
            pipe = client.pipeline()
            redis_key = f"rl:{key}"
            pipe.incr(redis_key)
            pipe.expire(redis_key, window_seconds, nx=True)
            count, _ = pipe.execute()
            client.close()
            return int(count) <= limit
        except RedisError:
            return None

    def _check_memory(self, key: str, limit: int, window_seconds: int) -> bool:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._memory_buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            return True

    def enforce(self, key: str, limit: int, window_seconds: int) -> None:
        allowed = self._check_redis(key, limit, window_seconds)
        if allowed is None:
            allowed = self._check_memory(key, limit, window_seconds)
        if not allowed:
            raise RateLimitError()

    def reset(self) -> None:
        with self._lock:
            self._memory_buckets.clear()
