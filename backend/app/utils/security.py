from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any
import uuid
import bcrypt
import jwt
from app.config import settings


def get_password_hash(password: str) -> str:
    """Hash password using bcrypt with standard salt."""
    salt = bcrypt.gensalt(rounds=12)
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify password against bcrypt hash."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8")
        )
    except Exception:
        return False


def _build_token(
    data: Dict[str, Any],
    *,
    token_type: str,
    expires_delta: timedelta,
) -> str:
    now = datetime.now(timezone.utc)
    expire = now + expires_delta
    to_encode = data.copy()
    to_encode.update({
        "exp": expire,
        "iat": int(now.timestamp()),
        "iat_ts": now.timestamp(),
        "jti": str(uuid.uuid4()),
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "token_type": token_type,
    })
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    """Create JWT access token signed with SECRET_KEY and bound to issuer/audience/jti."""
    delta = expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return _build_token(data, token_type="access", expires_delta=delta)


def create_refresh_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    """Create JWT refresh token for rotating session credentials."""
    delta = expires_delta or timedelta(minutes=settings.REFRESH_TOKEN_EXPIRE_MINUTES)
    return _build_token(data, token_type="refresh", expires_delta=delta)


def decode_access_token(token: str, expected_type: Optional[str] = "access") -> Optional[Dict[str, Any]]:
    """Decode and validate JWT signature, expiry, issuer/audience, and token_type."""
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
            audience=settings.JWT_AUDIENCE,
            issuer=settings.JWT_ISSUER,
        )
        if expected_type and payload.get("token_type", "access") != expected_type:
            return None
        return payload
    except jwt.PyJWTError:
        return None

